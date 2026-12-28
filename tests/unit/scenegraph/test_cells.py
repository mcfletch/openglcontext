"""Meshes gathered by cell of the ground and level of detail into chains (no GL)."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes, cells, lod, rayproxy, surfaces
from OpenGLContext.scenegraph.surfaces import Geometry

TANGENT = lod.viewer_tangent()


def box(x, z, size=4.0, height=6.0):
    return surfaces.moved(surfaces.block((size, height, size)), (x, height / 2.0, z))


def shape_of(key, geometry):
    shape = basenodes.Shape()
    shape.key, shape.vertices = key, len(geometry.positions)
    return shape


def gathered():
    grid = cells.CellLevels(50.0, 3)
    grid.add(grid.cell_of(10, 10), 0, 'wall', box(10, 10))
    grid.add(grid.cell_of(20, 20), 0, 'wall', box(20, 20))
    grid.add(grid.cell_of(10, 10), 1, 'wall', box(10, 10))
    grid.add(grid.cell_of(10, 10), 2, 'wall', box(10, 10))
    grid.add(grid.cell_of(20, 20), 2, 'wall', box(20, 20))
    grid.add(grid.cell_of(-80, 5), 0, 'wall', box(-80, 5))
    grid.add(grid.cell_of(-80, 5), 1, 'roof', box(-80, 5))
    return grid


def test_a_point_is_in_the_square_of_the_ground_it_stands_on():
    grid = cells.CellLevels(50.0, 2)
    assert grid.cell_of(0.0, 0.0) == (0, 0) and grid.cell_of(49.9, 99.9) == (0, 1)
    assert grid.cell_of(-0.1, -50.1) == (-1, -2)


def test_a_cell_is_one_node_whose_levels_are_the_meshes_added_at_each():
    nodes = gathered().nodes(shape_of, (60.0, 120.0), cull=300.0)
    assert len(nodes) == 2
    near = next(node for node in nodes if node.center[0] > 0)
    assert isinstance(near, lod.ScreenCoverageLOD) and len(near.level) == 3
    assert [len(level.children) for level in near.level] == [1, 1, 1]
    # the two buildings of the cell are merged into the cell's one shape of that key
    assert (near.level[0].children[0].key, near.level[0].children[0].vertices) == ('wall', 2 * 24)


def test_a_level_with_nothing_in_it_is_an_empty_group_so_the_levels_keep_their_numbers():
    far = next(node for node in gathered().nodes(shape_of, (60.0, 120.0)) if node.center[0] < 0)
    assert [len(level.children) for level in far.level] == [1, 1, 0]


def test_the_sphere_of_a_cell_holds_everything_in_it():
    grid = gathered()
    node = next(node for node in grid.nodes(shape_of, (60.0, 120.0)) if node.center[0] > 0)
    corners = np.array([(8, 0, 8), (22, 6, 22), (8, 6, 22), (22, 0, 8)], 'f8')
    assert (np.linalg.norm(corners - np.asarray(node.center), axis=1) <= node.radius + 1e-6).all()
    assert node.radius > 0


def test_a_level_hands_over_where_the_nearest_part_of_the_cell_is_the_distance_asked():
    node = next(node for node in gathered().nodes(shape_of, (60.0, 120.0), cull=300.0) if node.center[0] > 0)
    r = node.radius
    assert node.screenCoverage[2] > 0
    assert list(node.screenCoverage) == sorted(node.screenCoverage, reverse=True)
    for distance, inside, outside in ((60.0, 0, 1), (120.0, 1, 2), (300.0, 2, lod.CULLED)):
        assert node.levelAt(distance + r - 0.5, 1.0, TANGENT) == inside
        assert node.levelAt(distance + r + 0.5, 1.0, TANGENT) == outside


def test_without_a_cull_distance_the_last_level_is_drawn_however_far():
    node = gathered().nodes(shape_of, (60.0, 120.0))[0]
    assert node.screenCoverage[-1] == 0.0
    assert node.levelAt(1.0e6, 1.0, TANGENT) == 2


def test_a_narrower_lens_keeps_a_level_further_out():
    node = gathered().nodes(shape_of, (60.0, 120.0))[0]
    distance = 60.0 + node.radius + 5.0
    assert node.levelAt(distance, 1.0, TANGENT) == 1
    assert node.levelAt(distance, 1.0, TANGENT / 2.0) == 0


def test_the_field_of_view_the_distances_are_stated_at_is_a_parameter():
    wide = gathered().nodes(shape_of, (60.0, 120.0), field_of_view=90.0)[0]
    narrow = gathered().nodes(shape_of, (60.0, 120.0), field_of_view=30.0)[0]
    assert wide.screenCoverage[0] < narrow.screenCoverage[0]
    distance = 60.0 + wide.radius + 0.5
    assert wide.levelAt(distance, 1.0, lod.viewer_tangent(90.0)) == 1
    assert narrow.levelAt(distance, 1.0, lod.viewer_tangent(30.0)) == 1


def test_distances_must_be_positive_and_rise():
    for bad in ((60.0, 60.0), (120.0, 60.0), (0.0, 60.0), (60.0,), (60.0, 120.0, 180.0)):
        with pytest.raises(ValueError):
            gathered().nodes(shape_of, bad)
    with pytest.raises(ValueError):
        gathered().nodes(shape_of, (60.0, 120.0), cull=100.0)


def test_the_triangles_of_each_level_are_counted():
    assert gathered().triangles() == [3 * 12, 2 * 12, 2 * 12]
    assert cells.CellLevels(50.0, 2).nodes(shape_of, (10.0,)) == []


def test_a_level_beyond_the_chain_is_refused():
    grid = cells.CellLevels(50.0, 2)
    with pytest.raises(ValueError):
        grid.add((0, 0), 2, 'wall', box(0, 0))
    assert isinstance(box(0, 0), Geometry)


def test_the_cells_and_what_each_holds_can_be_asked_for():
    grid = gathered()
    assert grid.occupied == [(0, 0), (-2, 0)]
    assert len(grid.geometry((0, 0), 0, 'wall').positions) == 2 * 24
    assert grid.geometry((0, 0), 1, 'roof') is None and grid.geometry((5, 5), 0, 'wall') is None


def test_the_shapes_of_the_chains_can_be_taken_out_of_the_ray_scene():
    nodes = gathered().nodes(shape_of, (60.0, 120.0), in_rays=False)
    assert all(shape.visibleToRays is False for node in nodes for level in node.level for shape in level.children)
    assert all(shape.visibleToRays is True for node in gathered().nodes(shape_of, (60.0, 120.0)) for level in node.level for shape in level.children)


def test_the_shapes_taken_out_of_the_ray_scene_leave_their_traced_shadow_to_the_proxy():
    nodes = gathered().nodes(shape_of, (60.0, 120.0), in_rays=False)
    assert all(shape.shadowByProxy is True for node in nodes for level in node.level for shape in level.children)
    assert all(shape.shadowByProxy is False for node in gathered().nodes(shape_of, (60.0, 120.0)) for level in node.level for shape in level.children)


def test_a_proxy_holds_one_shape_of_each_key_of_the_coarsest_level_across_all_cells():
    proxy = gathered().ray_proxy(shape_of)
    assert isinstance(proxy, rayproxy.RayProxy)
    assert sorted(shape.key for shape in proxy.children) == ['wall']
    assert proxy.children[0].vertices == (2 + 0) * 24, 'two cells hold the last level, as a wall each'
    fine = gathered().ray_proxy(shape_of, level=0)
    assert fine.children[0].vertices == 3 * 24
    assert sorted(shape.key for shape in gathered().ray_proxy(shape_of, level=1).children) == ['roof', 'wall']
    assert all(shape.visibleToRays is True and shape.collides is False for shape in proxy.children)


def test_a_level_that_is_not_in_the_chain_has_no_proxy():
    with pytest.raises(ValueError):
        gathered().ray_proxy(shape_of, level=3)


def test_a_level_can_hand_over_by_the_distance_to_the_middle_of_the_cell():
    node = gathered().nodes(shape_of, (60.0, 120.0), cull=300.0, from_centre=True)[0]
    for distance, inside, outside in ((60.0, 0, 1), (120.0, 1, 2), (300.0, 2, lod.CULLED)):
        assert node.levelAt(distance - 0.5, 1.0, TANGENT) == inside
        assert node.levelAt(distance + 0.5, 1.0, TANGENT) == outside
