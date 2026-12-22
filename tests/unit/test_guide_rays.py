"""The examples of the rendering guide's ray scene chapter (``docs/guide/examples/rays_*.py``) show what the page says they do."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest

from tests.unit.guide_examples import load


@pytest.fixture(scope='module')
def soup() -> tuple[Any, Any, Any, Any]:
    """The module, 2,000 triangles and 100 rays at them with the distances to the points they aim at."""
    bvh = load('rays_bvh')
    origins, directions, distances = bvh.make_rays(100)
    return bvh, bvh.make_triangles(2000), (origins, directions), distances


def test_a_triangle_is_met_where_the_ray_is_inside_its_edges_and_not_elsewhere() -> None:
    bvh = load('rays_bvh')
    one = bvh.Triangles(np.zeros((1, 3)), np.array([(1.0, 0.0, 0.0)]), np.array([(0.0, 1.0, 0.0)]))
    down = np.array([0.0, 0.0, -1.0])
    assert bvh.moller_trumbore(np.array([0.25, 0.25, 2.0]), down, one)[0] == pytest.approx(2.0)
    assert np.isinf(bvh.moller_trumbore(np.array([0.75, 0.75, 2.0]), down, one)[0])
    assert np.isinf(bvh.moller_trumbore(np.array([0.25, 0.25, 2.0]), np.array([1.0, 0.0, 0.0]), one)[0])
    assert np.isinf(bvh.moller_trumbore(np.array([0.25, 0.25, -2.0]), down, one)[0])
    assert np.isinf(bvh.moller_trumbore(np.array([0.25, 0.25, 2.0]), down, one, reach=1.5)[0])
    assert bvh.moller_trumbore(np.array([0.25, 0.25, -2.0]), -down, one)[0] == pytest.approx(2.0)


def test_every_triangle_is_in_one_leaf_and_every_box_holds_what_is_below_it(soup: Any) -> None:
    bvh, triangles, _rays, _distances = soup
    tree = bvh.build(*triangles.bounds())
    lo, hi = triangles.bounds()
    leaves = np.flatnonzero(tree.left < 0)
    covered = np.concatenate([tree.order[tree.first[leaf]:tree.first[leaf] + tree.count[leaf]] for leaf in leaves])
    assert sorted(covered) == list(range(len(triangles)))
    assert tree.count[leaves].max() <= tree.leaf_size
    for leaf in leaves:
        held = tree.order[tree.first[leaf]:tree.first[leaf] + tree.count[leaf]]
        assert (tree.lo[leaf] <= lo[held]).all() and (tree.hi[leaf] >= hi[held]).all()
    inner = np.flatnonzero(tree.left >= 0)
    for node in inner:
        for child in (tree.left[node], tree.right[node]):
            assert child > node
            assert (tree.lo[node] <= tree.lo[child]).all() and (tree.hi[node] >= tree.hi[child]).all()
    assert (len(tree.left), tree.depth()) == (1023, 10)


def test_closest_hit_and_any_hit_agree_with_testing_every_triangle(soup: Any) -> None:
    bvh, triangles, (origins, directions), distances = soup
    found = bvh.compare(triangles, origins, directions, distances)
    assert found['nearest_error'] == pytest.approx(0.0, abs=1e-9)
    assert found['disagreements'] == 0
    assert 0.2 < found['hit_share'] < 1.0 and 0.2 < found['blocked_share'] < 1.0


def test_a_query_tests_a_few_dozen_boxes_and_triangles_where_brute_force_tests_every_triangle(soup: Any) -> None:
    bvh, triangles, (origins, directions), distances = soup
    found = bvh.compare(triangles, origins, directions, distances)
    assert found['brute_triangles'] == 2000
    assert found['closest_boxes'] == pytest.approx(52.3, abs=0.1)
    assert found['closest_triangles'] == pytest.approx(25.2, abs=0.1)
    assert found['closest_boxes'] + found['closest_triangles'] < found['brute_triangles'] / 20


def test_four_times_the_triangles_cost_the_ray_about_one_and_a_half_times_the_boxes() -> None:
    bvh = load('rays_bvh')
    origins, directions, distances = bvh.make_rays(100)
    small = bvh.compare(bvh.make_triangles(2000), origins, directions, distances)
    large = bvh.compare(bvh.make_triangles(8000), origins, directions, distances)
    assert (large['closest_boxes'], large['closest_triangles']) == (pytest.approx(74.1, abs=0.1), pytest.approx(33.4, abs=0.1))
    assert large['nearest_error'] == pytest.approx(0.0, abs=1e-9) and large['disagreements'] == 0
    assert large['closest_boxes'] / small['closest_boxes'] == pytest.approx(1.4, abs=0.05)


def test_a_larger_leaf_trades_box_tests_for_triangle_tests(soup: Any) -> None:
    bvh, triangles, (origins, directions), distances = soup
    found = {size: bvh.compare(triangles, origins, directions, distances, size) for size in (1, 4, 16)}
    assert [(round(found[size]['closest_boxes'], 1), round(found[size]['closest_triangles'], 1)) for size in (1, 4, 16)] == [(77.5, 5.1), (52.3, 25.2), (30.4, 78.7)]


def test_a_shadow_ray_that_stops_at_the_first_hit_tests_less_than_a_ray_for_the_nearest(soup: Any) -> None:
    bvh, triangles, (origins, directions), distances = soup
    found = bvh.compare(triangles, origins, directions, distances)
    assert found['any_boxes'] == pytest.approx(39.7, abs=0.1)
    assert found['any_triangles'] == pytest.approx(17.7, abs=0.1)
    assert found['any_boxes'] < found['closest_boxes'] and found['any_triangles'] < found['closest_triangles']


def test_a_ray_that_misses_every_box_costs_one_test() -> None:
    bvh = load('rays_bvh')
    triangles = bvh.make_triangles(500)
    tree = bvh.build(*triangles.bounds())
    counts = bvh.Counts()
    found = bvh.closest_hit(tree, triangles, np.array([5.0, 5.0, 5.0]), np.array([1.0, 0.0, 0.0]), counts)
    assert np.isinf(found) and (counts.boxes, counts.triangles) == (1, 0)


def test_a_ray_along_an_axis_does_not_divide_by_zero() -> None:
    bvh = load('rays_bvh')
    triangles = bvh.make_triangles(500)
    tree = bvh.build(*triangles.bounds())
    origin, direction = np.array([0.5, 0.5, 4.0]), np.array([0.0, 0.0, -1.0])
    assert bvh.closest_hit(tree, triangles, origin, direction, bvh.Counts()) == pytest.approx(bvh.brute_force(triangles, origin, direction, bvh.Counts()))


def moved_triangles(bvh: Any, spread: float, count: int = 600) -> tuple[Any, Any]:
    triangles = bvh.make_triangles(count)
    return triangles, triangles.moved((np.random.default_rng(4).random((count, 3)) - 0.5) * 2.0 * spread)


def test_a_refitted_tree_answers_as_a_tree_built_again_does() -> None:
    bvh = load('rays_bvh')
    triangles, moved = moved_triangles(bvh, 0.3)
    tree = bvh.build(*triangles.bounds())
    bvh.refit(tree, *moved.bounds())
    origins, directions, _distances = bvh.make_rays(40)
    for origin, direction in zip(origins, directions, strict=True):
        assert bvh.closest_hit(tree, moved, origin, direction, bvh.Counts()) == pytest.approx(bvh.brute_force(moved, origin, direction, bvh.Counts()))


def test_a_refit_with_nothing_moved_changes_no_box() -> None:
    bvh = load('rays_bvh')
    triangles = bvh.make_triangles(300)
    tree = bvh.build(*triangles.bounds())
    before = tree.lo.copy(), tree.hi.copy()
    bvh.refit(tree, *triangles.bounds())
    assert np.array_equal(tree.lo, before[0]) and np.array_equal(tree.hi, before[1])


def test_a_refit_costs_about_a_rebuild_for_a_small_move_and_several_times_more_for_a_large_one() -> None:
    bvh = load('rays_bvh')
    small = bvh.refit_against_rebuild(2000, 100, 0.02)
    large = bvh.refit_against_rebuild(2000, 100, 0.5)
    assert small['refit_boxes'] == pytest.approx(59.8, abs=0.1) and small['rebuild_boxes'] == pytest.approx(58.0, abs=0.1)
    assert small['refit_boxes'] < 1.1 * small['rebuild_boxes']
    assert large['refit_boxes'] == pytest.approx(491.3, abs=0.1) and large['rebuild_boxes'] == pytest.approx(72.1, abs=0.1)
    assert large['refit_boxes'] > 5.0 * large['rebuild_boxes']


def test_rays_through_instances_find_what_testing_every_instance_triangle_finds() -> None:
    bvh = load('rays_bvh')
    field = bvh.instance_field()
    found = bvh.two_level_compare(field)
    assert found['error'] < 1e-9 and found['hit_share'] > 0.25
    assert found['triangles'] < found['brute_triangles'] / 100
    assert (found['boxes'], found['triangles']) == (pytest.approx(44.2, abs=0.1), pytest.approx(12.3, abs=0.1))


def test_moving_an_instance_builds_the_top_level_alone_and_the_rays_follow_it() -> None:
    bvh = load('rays_bvh')
    field = bvh.instance_field()
    flat_cost = bvh.build(*field.flat().bounds()).sorted
    bottom = field.bottom
    top_cost = field.move(3, field.offsets[3] + (0.0, 0.2, 0.0))
    assert field.bottom is bottom
    assert top_cost == 118 and flat_cost == 54520
    assert bvh.two_level_compare(field)['error'] < 1e-9


@pytest.fixture(scope='module')
def device() -> Iterator[Any]:
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    scene = load('rays_scene')
    opened = scene.open_device(True)
    if not opened.ray_queries:
        opened.close()
        pytest.skip('%s offers no ray queries' % (opened.description,))
    yield opened
    opened.close()


def test_a_scene_is_built_in_place_while_it_has_room_and_is_another_structure_when_it_outgrows_it(device: Any) -> None:
    changes = load('rays_scene').scene_changes(device)
    assert [(name, answer, version, built) for name, answer, version, built in changes] == [
        ('two placements', True, 1, 1),
        ('the same two', False, 1, 1),
        ('one of them moved', False, 2, 1),
        ('a third placement', False, 3, 1),
        ('200 placements', True, 4, 1),
    ]


def pixel(picture: np.ndarray, x: float, y: float, reach: float = 1.0) -> np.ndarray:
    """The pixel under the world point ``(x, y)`` of a camera that sees x and y from ``-reach`` to ``reach``."""
    size = picture.shape[0]
    return np.asarray(picture[int((reach - y) / (2.0 * reach) * size), int((x + reach) / (2.0 * reach) * size)])


def test_a_ray_query_in_a_fragment_shader_meets_both_triangles_and_reads_their_data(device: Any) -> None:
    scene = load('rays_scene')
    picture = scene.ray_query_picture(device, 16)
    if picture is None:
        pytest.skip('no WGSL to SPIR-V translator (naga)')
    assert tuple(pixel(picture, -0.8, -0.3)) == (255, scene.SQUARE_DATA[0], 0, 255)
    assert tuple(pixel(picture, 0.2, -0.3)) == (255, scene.SQUARE_DATA[1], 0, 255)
    assert tuple(pixel(picture, 0.0, 0.8)) == (0, 0, 0, 255)


def test_a_triangle_on_the_far_side_of_the_hypotenuse_is_not_met(device: Any) -> None:
    picture = load('rays_scene').ray_query_picture(device, 16)
    if picture is None:
        pytest.skip('no WGSL to SPIR-V translator (naga)')
    assert pixel(picture, -0.15, 0.35)[0] == 0


def test_the_ray_tracing_pipeline_draws_two_triangles_and_the_nearer_one_hides_the_other(device: Any) -> None:
    if not device.ray_tracing:
        pytest.skip('%s offers no ray tracing pipeline' % (device.description,))
    picture = load('rays_scene').pipeline_picture(device, 32).astype(int)
    assert tuple(pixel(picture, -1.1, -0.45, 2.0)[:3]) == (255, 0, 0)
    assert tuple(pixel(picture, -0.4, -0.1, 2.0)[:3]) == (0, 255, 0)
    assert tuple(pixel(picture, -0.8, -0.2, 2.0)[:3]) == (0, 255, 0)
    assert tuple(pixel(picture, 1.0, 1.0, 2.0)[:3]) == (0, 0, 0)
