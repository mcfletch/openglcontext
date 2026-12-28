"""The arithmetic of baking lightmaps: layout, texels, direct light, radiance cubes and the fit (no GL)."""
import numpy as np
import pytest

from OpenGLContext.passes import lightmapbake as bake
from OpenGLContext.passes import lightmapcoding, mirrorprobe


def box(size=(2.0, 1.0, 3.0)):
    """Six faces of 4 vertices each, facing outward: ``(positions, normals, triangles)``."""
    sx, sy, sz = (s / 2 for s in size)
    positions, normals, triangles = [], [], []
    for axis in range(3):
        for sign in (-1, 1):
            n = np.zeros(3)
            n[axis] = sign
            a, b = [i for i in range(3) if i != axis]
            corners = []
            for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = np.zeros(3)
                p[axis] = sign * (sx, sy, sz)[axis]
                p[a] = u * (sx, sy, sz)[a]
                p[b] = v * (sx, sy, sz)[b]
                corners.append(p)
            base = len(positions)
            positions.extend(corners)
            normals.extend([n] * 4)
            order = [0, 1, 2, 0, 2, 3]
            if np.dot(np.cross(corners[1] - corners[0], corners[2] - corners[0]), n) < 0:
                order = [0, 2, 1, 0, 3, 2]
            triangles.extend((base + order[i], base + order[i + 1], base + order[i + 2]) for i in (0, 3))
    return np.array(positions), np.array(normals), np.array(triangles)


def welded_box():
    """The same box with its eight corners shared, so a chart boundary needs vertices split."""
    corners = np.array([[x, y, z] for x in (-1, 1) for y in (-0.5, 0.5) for z in (-1.5, 1.5)], float)
    positions, normals, triangles = box()
    index = {tuple(c): i for i, c in enumerate(corners)}
    shared = np.array([index[tuple(p)] for p in positions])
    return corners, shared[triangles]


def area_of(positions, triangles):
    a, b, c = (positions[triangles[:, k]] for k in range(3))
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)


# --- packing ---------------------------------------------------------------------------------

def test_packed_rectangles_lie_inside_the_square_and_apart():
    sizes = np.array([(10, 20), (30, 5), (7, 7), (15, 15), (22, 9)])
    offsets = bake.pack_rectangles(sizes, 64)
    assert offsets is not None
    for (x, y), (w, h) in zip(offsets, sizes):
        assert x >= 0 and y >= 0 and x + w <= 64 and y + h <= 64
    for i in range(len(sizes)):
        for j in range(i):
            apart = (offsets[i, 0] + sizes[i, 0] <= offsets[j, 0] or offsets[j, 0] + sizes[j, 0] <= offsets[i, 0]
                     or offsets[i, 1] + sizes[i, 1] <= offsets[j, 1] or offsets[j, 1] + sizes[j, 1] <= offsets[i, 1])
            assert apart


def test_rectangles_that_do_not_fit_are_not_packed():
    assert bake.pack_rectangles(np.array([(40, 40), (40, 40)]), 64) is None
    assert bake.pack_rectangles(np.array([(65, 2)]), 64) is None


# --- layout ----------------------------------------------------------------------------------

def test_a_box_is_six_charts_and_every_face_is_in_the_atlas():
    positions, normals, triangles = box()
    layout = bake.generate_layout(positions, normals, triangles, texels_per_unit=16.0)
    assert len(np.unique(layout.chart)) == 6
    assert layout.uv.min() >= 0.0 and layout.uv.max() <= 1.0
    assert layout.size & (layout.size - 1) == 0
    assert np.array_equal(positions[layout.source][layout.triangles], positions[triangles])


def test_vertices_shared_between_charts_are_split():
    corners, triangles = welded_box()
    layout = bake.generate_layout(corners, corners / np.linalg.norm(corners, axis=1, keepdims=True), triangles)
    assert len(layout.source) == 24 and len(corners) == 8


def test_texel_density_is_the_one_asked_for():
    positions, normals, triangles = box()
    layout = bake.generate_layout(positions, normals, triangles, texels_per_unit=20.0)
    texels = layout.uv[layout.triangles]
    e1, e2 = texels[:, 1] - texels[:, 0], texels[:, 2] - texels[:, 0]
    in_uv = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) * layout.size ** 2
    ratio = in_uv.sum() / area_of(positions, triangles).sum()
    assert ratio == pytest.approx(layout.texels_per_unit ** 2, rel=0.05)
    assert layout.texels_per_unit == 20.0


def test_charts_do_not_share_texels():
    positions, normals, triangles = box()
    layout = bake.generate_layout(positions, normals, triangles, texels_per_unit=16.0)
    owners = np.zeros((layout.size, layout.size), int)
    texels = bake.texel_samples(layout.uv, layout.triangles, positions[layout.source], normals[layout.source],
                                layout.size)
    for chart in np.unique(layout.chart):
        keep = layout.chart[texels.triangle] == chart
        owners[texels.pixel[keep, 1], texels.pixel[keep, 0]] += 1
    assert owners.max() == 1


def test_the_density_falls_to_fit_the_largest_atlas_allowed():
    positions, normals, triangles = box((20.0, 10.0, 30.0))
    layout = bake.generate_layout(positions, normals, triangles, texels_per_unit=64.0, max_size=256)
    assert layout.size <= 256
    assert layout.texels_per_unit < 64.0


def test_a_mesh_with_no_triangles_has_no_layout():
    with pytest.raises(ValueError):
        bake.generate_layout(np.zeros((3, 3)), np.zeros((3, 3)), np.zeros((0, 3), int))


def test_a_sphere_is_cut_where_its_surface_turns_by_more_than_the_angle():
    rings, around = 12, 16
    points, tris = [], []
    for i in range(rings + 1):
        theta = np.pi * i / rings
        for j in range(around):
            phi = 2 * np.pi * j / around
            points.append((np.sin(theta) * np.cos(phi), np.cos(theta), np.sin(theta) * np.sin(phi)))
    for i in range(rings):
        for j in range(around):
            a, b = i * around + j, i * around + (j + 1) % around
            c, d = a + around, b + around
            tris += [(a, c, b), (b, c, d)]
    points = np.array(points)
    layout = bake.generate_layout(points, points, np.array(tris), texels_per_unit=24.0)
    assert 5 <= len(np.unique(layout.chart)) <= 40


# --- texels ----------------------------------------------------------------------------------

def quad_layout(size=2.0, density=8.0):
    positions = np.array([(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)], float) * (size / 2)
    normals = np.tile([0.0, 1.0, 0.0], (4, 1))
    triangles = np.array([(0, 2, 1), (0, 3, 2)])
    return positions, normals, triangles, bake.generate_layout(positions, normals, triangles, density)


def test_texels_cover_the_surface_and_carry_its_position_and_normal():
    positions, normals, triangles, layout = quad_layout()
    texels = bake.texel_samples(layout.uv, layout.triangles, positions[layout.source], normals[layout.source],
                                layout.size)
    assert len(texels.pixel) == pytest.approx((2.0 * layout.texels_per_unit + 1) ** 2, rel=0.02)
    assert np.allclose(texels.position[:, 1], 0.0)
    assert np.abs(texels.position[:, [0, 2]]).max() <= 1.0 + 1e-9
    assert np.allclose(texels.normal, [0, 1, 0])
    assert texels.mask.sum() == len(texels.pixel)


def test_a_texel_is_the_point_its_middle_is_on():
    positions, normals, triangles, layout = quad_layout()
    texels = bake.texel_samples(layout.uv, layout.triangles, positions[layout.source], normals[layout.source],
                                layout.size)
    mapped = (texels.pixel + 0.5) / layout.size
    for t in (0, len(mapped) // 2, len(mapped) - 1):
        triangle = layout.triangles[texels.triangle[t]]
        a, b, c = layout.uv[triangle]
        m = np.array([a - c, b - c]).T
        w = np.linalg.solve(m, mapped[t] - c)
        weights = np.array([w[0], w[1], 1 - w.sum()])
        assert weights @ positions[layout.source][triangle] == pytest.approx(texels.position[t], abs=1e-9)


def test_a_triangle_smaller_than_a_texel_takes_the_texel_its_middle_is_in():
    uv = np.array([[0.30, 0.30], [0.32, 0.30], [0.31, 0.32]])
    positions = np.array([[0, 0, 0], [0.1, 0, 0], [0, 0, 0.1]], float)
    normals = np.tile([0.0, 1.0, 0.0], (3, 1))
    texels = bake.texel_samples(uv, np.array([[0, 1, 2]]), positions, normals, 16)
    assert len(texels.pixel) == 1


def test_dilation_fills_the_texels_beside_covered_ones_and_does_not_wrap():
    image = np.zeros((6, 6, 1))
    mask = np.zeros((6, 6), bool)
    image[2, 2] = 4.0
    mask[2, 2] = True
    filled, valid = bake.dilate(image, mask, iterations=1)
    assert valid.sum() == 9
    assert filled[1:4, 1:4].min() == 4.0
    assert filled[5, 5] == 0.0
    corner = np.zeros((4, 4, 1))
    covered = np.zeros((4, 4), bool)
    corner[0, 0] = 1.0
    covered[0, 0] = True
    _, wrapped = bake.dilate(corner, covered, iterations=1)
    assert not wrapped[3, 3] and not wrapped[0, 3] and not wrapped[3, 0]


# --- direct light ----------------------------------------------------------------------------

UP = np.array([[0.0, 1.0, 0.0]])
FLOOR = np.array([[0.0, 0.0, 0.0]])


def test_a_directional_light_gives_its_colour_by_the_cosine_over_pi():
    light = bake.BakeLight('directional', (2.0, 1.0, 0.5), direction=(0.0, -1.0, 0.0))
    irradiance, vector = bake.direct_irradiance(FLOOR, UP, [light])
    assert irradiance[0] == pytest.approx(np.array([2.0, 1.0, 0.5]) / np.pi)
    slant = np.array([[0.6, 0.8, 0.0]])
    assert bake.direct_irradiance(FLOOR, slant, [light])[0][0] == pytest.approx(0.8 * np.array([2.0, 1.0, 0.5]) / np.pi)
    assert vector[0, 0] == pytest.approx(np.array([0.0, 2.0 / np.pi, 0.0]))


def test_a_point_light_falls_off_as_its_attenuation_says():
    light = bake.BakeLight('point', (4.0, 4.0, 4.0), position=(0.0, 2.0, 0.0), attenuation=(0.0, 0.0, 1.0), floor=1e-4)
    assert bake.direct_irradiance(FLOOR, UP, [light])[0][0, 0] == pytest.approx(4.0 / 4.0 / np.pi)
    x3d = bake.BakeLight('point', (4.0, 4.0, 4.0), position=(0.0, 2.0, 0.0), attenuation=(1.0, 0.0, 0.0))
    assert bake.direct_irradiance(FLOOR, UP, [x3d])[0][0, 0] == pytest.approx(4.0 / np.pi)


def test_a_point_light_past_its_radius_lights_nothing():
    light = bake.BakeLight('point', (1.0, 1.0, 1.0), position=(0.0, 2.0, 0.0), radius=1.5)
    assert bake.direct_irradiance(FLOOR, UP, [light])[0][0, 0] == 0.0


def test_a_spot_light_lights_inside_its_cone_only():
    light = bake.BakeLight('spot', (1.0, 1.0, 1.0), position=(0.0, 2.0, 0.0), direction=(0.0, -1.0, 0.0),
                           beam_width=0.2, cutoff=0.4)
    inside = bake.direct_irradiance(FLOOR, UP, [light])[0][0, 0]
    outside = bake.direct_irradiance(np.array([[3.0, 0.0, 0.0]]), UP, [light])[0][0, 0]
    assert inside > 0.1 and outside == 0.0


def test_light_from_behind_the_surface_is_no_irradiance_on_its_normal_and_the_surface_shades_it():
    light = bake.BakeLight('directional', (1.0, 1.0, 1.0), direction=(0.0, 1.0, 0.0))
    assert bake.direct_irradiance(FLOOR, UP, [light])[0][0, 0] == 0.0
    floor = np.array([[[-5.0, 0.0, -5.0], [5.0, 0.0, -5.0], [0.0, 0.0, 5.0]]])
    assert not bake.direct_irradiance(FLOOR, UP, [light], floor)[1].any()


def test_a_triangle_between_a_point_and_the_light_shadows_it():
    light = bake.BakeLight('point', (1.0, 1.0, 1.0), position=(0.0, 3.0, 0.0))
    shade = np.array([[[-1.0, 1.0, -1.0], [1.0, 1.0, -1.0], [0.0, 1.0, 1.0]]])
    assert bake.direct_irradiance(FLOOR, UP, [light], shade)[0][0, 0] == 0.0
    aside = bake.direct_irradiance(np.array([[5.0, 0.0, 0.0]]), UP, [light], shade)[0][0, 0]
    assert aside > 0.0


def test_a_triangle_behind_the_light_does_not_shadow_a_directional_light_from_above():
    light = bake.BakeLight('directional', (1.0, 1.0, 1.0), direction=(0.0, -1.0, 0.0))
    below = np.array([[[-1.0, -1.0, -1.0], [1.0, -1.0, -1.0], [0.0, -1.0, 1.0]]])
    assert bake.direct_irradiance(FLOOR, UP, [light], below)[0][0, 0] > 0.0


def test_segments_are_blocked_by_triangles_from_either_side_and_not_at_their_ends():
    tri = np.array([[[0.0, 0.0, -1.0], [2.0, 0.0, -1.0], [0.0, 0.0, 1.0]]])
    above, below = np.array([[0.5, 1.0, 0.0]]), np.array([[0.5, -1.0, 0.0]])
    assert bake.segment_blocked(above, below, tri)[0]
    assert bake.segment_blocked(below, above, tri)[0]
    assert not bake.segment_blocked(above, np.array([[0.5, 0.0, 0.0]]), tri)[0]
    assert not bake.segment_blocked(above, above + [0.0, 1.0, 0.0], tri)[0]


def _triangle_soup(count, seed):
    """``count`` small triangles scattered in a 20 m box, and a floor-sized one that spans many cells."""
    rng = np.random.default_rng(seed)
    centres = rng.uniform(-10.0, 10.0, (count, 1, 3))
    soup = centres + rng.uniform(-0.6, 0.6, (count, 3, 3))
    floor = np.array([[[-30.0, -10.5, -30.0], [30.0, -10.5, -30.0], [0.0, -10.5, 40.0]]])
    return np.concatenate([soup, floor])


@pytest.mark.parametrize('seed', [1, 2, 3])
@pytest.mark.parametrize('toward', [(0.0, 1.0, 0.0), (0.4, 0.8, -0.3), (-0.9, 0.1, 0.2)])
def test_a_directional_search_agrees_with_testing_every_triangle(seed, toward):
    rng = np.random.default_rng(seed + 10)
    origins = rng.uniform(-12.0, 12.0, (1500, 3))
    toward = np.asarray(toward) / np.linalg.norm(toward)
    triangles = _triangle_soup(400, seed)
    reach = 50.0
    expected = bake.segment_blocked(origins, origins + toward * reach, triangles)
    found = bake.directional_blocked(origins, toward, triangles, reach)
    assert expected.any() and not expected.all()
    assert (found == expected).all()


@pytest.mark.parametrize('seed', [1, 2, 3])
@pytest.mark.parametrize('light', [(0.5, 2.0, -1.0), (40.0, 60.0, -50.0), (0.0, -30.0, 3.0), (9.0, 9.0, 9.0)])
def test_a_point_search_agrees_with_testing_every_triangle(seed, light):
    rng = np.random.default_rng(seed + 20)
    origins = rng.uniform(-12.0, 12.0, (1500, 3))
    triangles = _triangle_soup(400, seed)
    expected = bake.segment_blocked(origins, np.tile(light, (len(origins), 1)), triangles)
    found = bake.point_blocked(origins, np.asarray(light), triangles)
    assert expected.any() and not expected.all()
    assert (found == expected).all()


def test_a_point_search_with_no_triangles_blocks_nothing():
    origins = np.zeros((4, 3))
    assert not bake.point_blocked(origins, np.array([0.0, 5.0, 0.0]), np.zeros((0, 3, 3))).any()


def test_a_directional_search_with_no_triangles_blocks_nothing():
    origins = np.zeros((4, 3))
    assert not bake.directional_blocked(origins, np.array([0.0, 1.0, 0.0]), np.zeros((0, 3, 3)), 10.0).any()
    assert not bake.directional_blocked(origins[:0], np.array([0.0, 1.0, 0.0]), np.zeros((1, 3, 3)), 10.0).any()


# --- the radiance cube ------------------------------------------------------------------------

@pytest.mark.parametrize('size', [8, 16, 32])
def test_the_texels_solid_angles_sum_to_the_sphere(size):
    assert bake.cube_solid_angles(size).sum() == pytest.approx(4 * np.pi, rel=2.0 / size ** 2 * 4)


def test_cube_directions_are_the_ones_the_cube_lookup_reads():
    directions = bake.cube_directions(16)
    assert np.allclose(np.linalg.norm(directions, axis=-1), 1.0)
    rng = np.random.default_rng(4)
    for d in rng.normal(size=(60, 3)):
        found = mirrorprobe.cube_lookup(directions.astype(np.float32), d)
        assert np.dot(found / np.linalg.norm(found), d / np.linalg.norm(d)) > np.cos(np.radians(8.0))


def test_a_uniform_environment_is_irradiance_one_on_every_side():
    cube = bake.ambient_cube(np.ones((6, 16, 16, 3)))
    assert cube == pytest.approx(np.ones((6, 3)), rel=0.01)


def test_a_sky_above_gives_its_radiance_to_up_half_to_the_sides_and_nothing_to_down():
    faces = np.where(bake.cube_directions(32)[..., 1:2] > 0.0, 1.0, 0.0) * np.ones((1, 1, 1, 3))
    cube = bake.ambient_cube(faces)
    assert cube[2] == pytest.approx([1.0] * 3, rel=0.02)
    assert cube[3] == pytest.approx([0.0] * 3, abs=1e-6)
    assert cube[0] == pytest.approx([0.5] * 3, rel=0.02)
    assert cube[4] == pytest.approx([0.5] * 3, rel=0.02)


def test_the_light_on_a_normal_is_the_ambient_cubes_weighted_by_the_squares_of_its_components():
    cube = np.arange(18, dtype=float).reshape(6, 3)
    assert bake.cube_irradiance(cube, np.array([0.0, 1.0, 0.0])) == pytest.approx(cube[2])
    assert bake.cube_irradiance(cube, np.array([0.0, -1.0, 0.0])) == pytest.approx(cube[3])
    n = np.array([0.6, -0.8, 0.0])
    assert bake.cube_irradiance(cube, n) == pytest.approx(0.36 * cube[0] + 0.64 * cube[3])


def test_the_irradiance_vector_is_the_difference_of_opposite_faces():
    cube = np.arange(18, dtype=float).reshape(6, 3)
    vector = bake.cube_vector(cube)
    assert vector.shape == (3, 3)
    assert vector[:, 1] == pytest.approx(cube[2] - cube[3])


# --- samples ---------------------------------------------------------------------------------

def _grid_texels(side=17):
    rows, columns = np.mgrid[0:side, 0:side]
    pixel = np.stack([columns.ravel(), rows.ravel()], axis=1)
    return bake.Texels(pixel, np.zeros((len(pixel), 3)), np.tile([0.0, 1.0, 0.0], (len(pixel), 1)),
                       np.zeros(len(pixel), int), side), np.zeros(len(pixel), int)


def test_the_lattice_takes_every_stepth_texel_of_a_chart_and_a_sample_at_least():
    texels, chart = _grid_texels(17)
    picked = bake.sample_lattice(texels, chart, 8)
    assert len(picked) == 9
    assert set(map(tuple, texels.pixel[picked])) == {(x, y) for x in (0, 8, 16) for y in (0, 8, 16)}
    tiny = bake.Texels(texels.pixel[:3], texels.position[:3], texels.normal[:3], chart[:3], 17)
    assert len(bake.sample_lattice(tiny, chart[:3], 64)) >= 1


def test_a_texel_on_a_sample_takes_its_value_and_the_rest_lie_between():
    texels, chart = _grid_texels(17)
    picked = bake.sample_lattice(texels, chart, 8)
    values = np.arange(len(picked), dtype=float)[:, None] * np.ones((1, 3))
    out = bake.interpolate_samples(texels.pixel[picked], chart[picked], values, texels.pixel, chart)
    assert out[picked] == pytest.approx(values, abs=1e-3)
    assert out.min() >= values.min() - 1e-9 and out.max() <= values.max() + 1e-9


def test_a_constant_stays_constant():
    texels, chart = _grid_texels(17)
    picked = bake.sample_lattice(texels, chart, 8)
    out = bake.interpolate_samples(texels.pixel[picked], chart[picked], np.full((len(picked), 3), 0.7),
                                   texels.pixel, chart)
    assert out == pytest.approx(0.7)


def test_interpolation_is_within_a_chart_only():
    pixel = np.array([[0, 0], [1, 0], [10, 0], [11, 0]])
    chart = np.array([0, 0, 1, 1])
    out = bake.interpolate_samples(pixel[[0, 2]], chart[[0, 2]], np.array([1.0, 5.0]), pixel, chart)
    assert out == pytest.approx([1.0, 1.0, 5.0, 5.0])


def _brute_interpolation(sample_pixel, values, pixel, nearest=4):
    distance = np.linalg.norm(pixel[:, None, :] - sample_pixel[None, :, :], axis=2)
    order = np.argsort(distance, axis=1)[:, :nearest]
    near = np.take_along_axis(distance, order, axis=1)
    weight = 1.0 / (near ** 2 + 1e-6)
    weight /= weight.sum(axis=1, keepdims=True)
    return np.einsum('nk,nk...->n...', weight, values[order])


def test_a_chart_taken_in_blocks_interpolates_as_one_taken_whole(monkeypatch):
    rng = np.random.default_rng(5)
    pixel = rng.integers(0, 400, (600, 2))
    pixel = np.unique(pixel, axis=0)
    chart = np.zeros(len(pixel), dtype=int)
    picked = np.arange(0, len(pixel), 7)
    values = rng.random((len(picked), 3))
    whole = bake.interpolate_samples(pixel[picked], chart[picked], values, pixel, chart)
    monkeypatch.setattr(bake, 'DISTANCE_BLOCK', 5 * len(picked) + 3)
    blocks = bake.interpolate_samples(pixel[picked], chart[picked], values, pixel, chart)
    assert blocks == pytest.approx(whole)
    assert blocks == pytest.approx(_brute_interpolation(pixel[picked], values, pixel))


def test_a_chart_of_many_texels_is_interpolated_in_bounded_memory():
    import tracemalloc  # noqa: PLC0415 kept with its use
    width = 300
    pixel = np.stack(np.meshgrid(np.arange(width), np.arange(width)), axis=-1).reshape(-1, 2)
    chart = np.zeros(len(pixel), dtype=int)
    picked = np.arange(0, len(pixel), 20)
    values = np.ones((len(picked), 3))
    tracemalloc.start()
    try:
        out = bake.interpolate_samples(pixel[picked], chart[picked], values, pixel, chart)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert out == pytest.approx(1.0)
    assert peak < 400e6, 'a distance for every texel and sample at once is %d MB' % (len(pixel) * len(picked) * 16 // 1e6)


# --- the model --------------------------------------------------------------------------------

def test_one_light_is_a_direction_and_a_directional_colour_and_no_ambient():
    toward = np.array([0.6, 0.8, 0.0])
    light = bake.BakeLight('directional', (2.0, 1.0, 0.5), direction=tuple(-toward))
    n = UP
    irradiance, vector = bake.direct_irradiance(FLOOR, n, [light])
    ambient, direction, directional = bake.fit_directional(vector, irradiance, n)
    assert direction[0] == pytest.approx(toward)
    assert ambient[0] == pytest.approx([0.0] * 3, abs=1e-9)
    assert directional[0] == pytest.approx(np.array([2.0, 1.0, 0.5]) / np.pi)


def test_the_light_a_normal_map_tilts_to_is_exact_where_one_light_dominates():
    toward = np.array([0.6, 0.8, 0.0])
    light = bake.BakeLight('directional', (2.0, 1.0, 0.5), direction=tuple(-toward))
    irradiance, vector = bake.direct_irradiance(FLOOR, UP, [light])
    terms = bake.fit_directional(vector, irradiance, UP)
    for tilt in (-0.4, 0.0, 0.3, 0.6):
        n = np.array([[np.sin(tilt), np.cos(tilt), 0.0]])
        expected = bake.direct_irradiance(FLOOR, n, [light])[0]
        assert lightmapcoding.irradiance(*terms, n) == pytest.approx(expected, abs=1e-9)


def test_light_from_every_side_alike_is_ambient_alone_and_points_up():
    cube = bake.ambient_cube(np.ones((6, 16, 16, 3)))
    vector = bake.cube_vector(cube)[None]
    irradiance = bake.cube_irradiance(cube, UP)
    ambient, direction, directional = bake.fit_directional(vector, irradiance, UP)
    assert ambient[0] == pytest.approx([1.0] * 3, rel=0.01)
    assert np.all(directional < 0.02)


def test_the_surfaces_own_irradiance_is_reproduced_by_the_model_whatever_the_light():
    rng = np.random.default_rng(9)
    for _ in range(20):
        faces = rng.uniform(0.0, 2.0, (6, 8, 8, 3))
        cube = bake.ambient_cube(faces)
        n = rng.normal(size=(1, 3))
        n /= np.linalg.norm(n)
        irradiance = bake.cube_irradiance(cube, n)
        terms = bake.fit_directional(bake.cube_vector(cube)[None], irradiance, n)
        assert lightmapcoding.irradiance(*terms, n) == pytest.approx(irradiance, abs=1e-9) \
            or (terms[0] == 0).any()


def test_a_sky_over_a_wall_leans_toward_the_sky_and_its_model_runs_a_third_above_the_light_there():
    """The model's stated error: sky light over a wall, tilted toward the sky by 30 degrees."""
    faces = np.where(bake.cube_directions(32)[..., 1:2] > 0.0, 1.0, 0.0) * np.ones((1, 1, 1, 3))
    cube = bake.ambient_cube(faces)
    wall = np.array([[1.0, 0.0, 0.0]])
    terms = bake.fit_directional(bake.cube_vector(cube)[None], bake.cube_irradiance(cube, wall), wall)
    assert terms[1][0] == pytest.approx([0.0, 1.0, 0.0], abs=0.02)
    tilt = np.array([[np.cos(np.radians(30)), np.sin(np.radians(30)), 0.0]])
    true = (1 + np.sin(np.radians(30))) / 2
    modelled = lightmapcoding.irradiance(*terms, tilt)[0, 0]
    assert modelled / true == pytest.approx(1.33, abs=0.05)


def slab_over_floor():
    """``(points, normals, triangles, facing)``: a floor, a ceiling facing it and a slab standing over half the floor, with the slab's top up."""
    def quad(y, x0, x1, up):
        corners = np.array([[x0, y, -1], [x1, y, -1], [x1, y, 1], [x0, y, 1]], float)
        return np.stack([corners[[0, 1, 2]], corners[[0, 2, 3]]]), np.tile([0.0, 1.0 if up else -1.0, 0.0], (2, 1))
    pieces = [quad(0.0, -2, 2, True), quad(4.0, -2, 2, False), quad(1.0, 0, 2, True)]
    triangles = np.concatenate([p[0] for p in pieces])
    facing = np.concatenate([p[1] for p in pieces])
    return triangles, facing


def test_a_floor_texel_under_a_slab_is_buried_and_one_in_the_open_is_not():
    triangles, facing = slab_over_floor()
    points = np.array([[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0], [1.0, 1.0, 0.0]])
    up = np.tile([0.0, 1.0, 0.0], (3, 1))
    buried = bake.buried_points(points, up, triangles, facing, reach=20.0)
    assert buried.tolist() == [True, False, False]


def test_a_texel_is_buried_by_which_way_a_surface_faces_and_not_by_its_winding():
    triangles, facing = slab_over_floor()
    flipped = triangles[:, [0, 2, 1]]
    points = np.array([[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0]])
    up = np.tile([0.0, 1.0, 0.0], (2, 1))
    assert bake.buried_points(points, up, flipped, facing, reach=20.0).tolist() == [True, False]


def test_a_ray_that_meets_nothing_buries_nothing():
    triangles, facing = slab_over_floor()
    out = bake.buried_points([[0.0, 5.0, 0.0]], [[0.0, 1.0, 0.0]], triangles, facing, reach=20.0)
    assert not out.any()
    assert not bake.buried_points(np.zeros((0, 3)), np.zeros((0, 3)), triangles, facing, reach=1.0).any()


def test_dropped_samples_are_dropped_and_a_chart_that_would_have_none_keeps_them():
    chosen = np.array([10, 11, 12, 13, 14])
    chart = np.array([0, 0, 0, 1, 1])
    buried = np.array([True, False, False, True, True])
    assert bake.drop_samples(chosen, chart, buried).tolist() == [11, 12, 13, 14]


def test_the_rim_texels_of_a_chart_are_those_with_a_side_neighbour_it_does_not_cover():
    columns, rows = np.meshgrid(np.arange(5), np.arange(5))
    square = np.stack([columns.ravel(), rows.ravel()], axis=1)
    pixel = np.concatenate([square, square + [10, 0]])
    chart = np.repeat([0, 1], 25)
    rim = bake.rim_texels(pixel, chart)
    assert rim[:25].sum() == 16
    assert not rim[:25].reshape(5, 5)[1:4, 1:4].any()
    assert (rim[:25] == rim[25:]).all()


def test_two_charts_side_by_side_in_the_atlas_are_each_rimmed():
    pixel = np.array([[0, 0], [1, 0], [2, 0], [0, 1], [1, 1], [2, 1], [0, 2], [1, 2], [2, 2],
                      [3, 0], [4, 0], [5, 0], [3, 1], [4, 1], [5, 1], [3, 2], [4, 2], [5, 2]])
    chart = np.repeat([0, 1], 9)
    rim = bake.rim_texels(pixel, chart)
    assert [int(i) for i in np.nonzero(~rim)[0]] == [4, 13]
    assert not bake.rim_texels(np.zeros((0, 2)), np.zeros(0)).any()
