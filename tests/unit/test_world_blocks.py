"""BlockAuthor and plan_tile: the blocks of facade buildings a tile of a city holds."""
import math
import pickle

import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.lod import ScreenCoverageLOD
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.world.blocks import BlockAuthor, BlockMaker, plan_tile
from OpenGLContext.world.grid import TileGrid
from OpenGLContext.world.tiles import GridTiles

EDGE, STREET = 128.0, 14.0


class AnyMaterial(dict):
    """A materials table that answers a material for every name, as many as are asked for."""

    def __missing__(self, name):
        material = self[name] = PhysicalMaterial(baseColor=(0.5, 0.5, 0.5))
        return material


def triangles_of(level):
    """The triangles of a level's arrays by key."""
    return sum(len(arrays[4]) // 3 for arrays in level.values())


def front_normal(building):
    """The way the building's front faces on the ground: +z turned by its yaw as the facade kit turns it."""
    return np.array([math.sin(building.yaw), math.cos(building.yaw)])


class TestThePlan:

    def test_a_tile_is_the_same_wherever_and_whenever_it_is_planned(self):
        assert plan_tile((3, -2), 1, EDGE, STREET) == plan_tile((3, -2), 1, EDGE, STREET)

    def test_another_tile_or_another_seed_is_another_plan(self):
        base = plan_tile((3, -2), 1, EDGE, STREET)
        assert plan_tile((3, -1), 1, EDGE, STREET) != base
        assert plan_tile((3, -2), 2, EDGE, STREET) != base

    def test_tiles_with_negative_keys_are_planned(self):
        assert len(plan_tile((-40, -7), 1, EDGE, STREET)) > 10

    def test_the_buildings_stand_in_the_ring_round_the_courtyard(self):
        inner = (EDGE - STREET) / 2.0
        for building in plan_tile((0, 0), 1, EDGE, STREET):
            assert abs(building.x) <= inner + 1e-6 and abs(building.z) <= inner + 1e-6
            assert max(abs(building.x), abs(building.z)) >= inner - 16.0, 'on the street side of the block, not in the courtyard'

    def test_every_front_faces_out_of_the_tile(self):
        for building in plan_tile((0, 0), 1, EDGE, STREET):
            outward = np.array([building.x, building.z])
            assert np.dot(front_normal(building), outward) > 0.0

    def test_the_floors_are_within_the_range_asked_for(self):
        floors = {building.floors for building in plan_tile((5, 5), 1, EDGE, STREET, floors=(4, 6))}
        assert floors and floors <= {4, 5, 6}

    def test_the_buildings_of_a_side_do_not_overlap_along_it(self):
        north = sorted((b for b in plan_tile((0, 0), 1, EDGE, STREET) if b.yaw == math.pi), key=lambda b: b.x)
        for left, right in zip(north, north[1:]):
            assert left.x + left.width / 2.0 <= right.x - right.width / 2.0 + 1e-6


@pytest.fixture(scope='module')
def maker():
    return BlockMaker(seed=1, edge=EDGE, street=STREET, levels=1)


@pytest.fixture(scope='module')
def two_levels():
    return BlockMaker(seed=1, edge=EDGE, street=STREET, levels=2)


class TestTheMaker:

    def test_a_tile_is_arrays_by_key_that_pickle_for_a_child_process(self, maker):
        payload = maker.make((0, 0))
        assert len(payload) == 1
        again = pickle.loads(pickle.dumps(payload))
        assert set(again[0]) == set(payload[0])
        assert all(isinstance(array, np.ndarray) for arrays in again[0].values() for array in arrays)

    def test_a_tile_is_a_dozen_shapes_however_many_buildings_it_holds(self, maker):
        keys = set(maker.make((0, 0))[0])
        assert len(plan_tile((0, 0), 1, EDGE, STREET)) > 15
        assert len(keys) <= 16
        assert {'ground', 'pad', 'room', 'roof'} <= keys and any(key.startswith('wall:') for key in keys)

    def test_the_same_tile_made_twice_is_the_same_arrays(self, maker):
        first, second = maker.make((2, 2))[0], maker.make((2, 2))[0]
        assert all(np.array_equal(a, b) for key in first for a, b in zip(first[key], second[key]))

    def test_the_geometry_stands_on_the_ground_below_the_tower_limit(self, maker):
        positions = np.concatenate([arrays[0] for key, arrays in maker.make((0, 0))[0].items() if key not in ('ground', 'pad')])
        assert positions[:, 1].min() >= -0.2, "a floor slab reaches half its depth below the ground floor"
        assert positions[:, 1].max() < 9 * 4.2 + 12.0
        assert np.abs(positions[:, [0, 2]]).max() <= EDGE / 2.0

    def test_a_second_level_is_flat_walls_in_far_fewer_triangles(self, two_levels):
        near, far = two_levels.make((0, 0))
        assert triangles_of(far) * 3 < triangles_of(near)

    @pytest.mark.parametrize('levels', [0, 3])
    def test_a_tile_has_one_or_two_levels(self, levels):
        with pytest.raises(ValueError, match='one or two levels'):
            BlockMaker(levels=levels)


class TestTheAuthor:

    @pytest.fixture
    def author(self, maker):
        return BlockAuthor(TileGrid(EDGE), AnyMaterial(), maker)

    def test_the_nodes_are_one_static_shape_for_each_key(self, author, maker):
        payload = maker.make((0, 0))
        content, nbytes = author.assemble((0, 0), payload)
        assert isinstance(content.group, basenodes.Group)
        assert content.shapes == len(payload[0]) == len(content.group.children)
        assert all(shape.geometry.static and shape.geometry.unique for shape in content.group.children)
        assert content.triangles == sum(len(arrays[4]) // 3 for arrays in payload[0].values())
        assert nbytes == sum(array.nbytes for arrays in payload[0].values() for array in arrays)

    def test_glass_and_the_inside_of_a_window_cast_no_shadow(self, author, maker):
        content, _ = author.assemble((0, 0), maker.make((0, 0)))
        casting = [shape.castShadow for shape, key in zip(content.group.children, maker.make((0, 0))[0])]
        assert casting.count(False) >= 3 and casting.count(True) >= 5

    def test_two_levels_are_one_level_of_detail_node_handing_over_by_distance(self, two_levels):
        author = BlockAuthor(TileGrid(EDGE), AnyMaterial(), two_levels, handover=200.0)
        content, _ = author.assemble((0, 0), two_levels.make((0, 0)))
        node = content.group.children[0]
        assert isinstance(node, ScreenCoverageLOD) and len(node.level) == 2
        assert node.screenCoverage[1] == 0.0 and 0.0 < node.screenCoverage[0] < 1.0
        assert content.shapes == len(node.level[0].children) + len(node.level[1].children)

    def test_a_nearer_handover_is_a_larger_coverage(self, two_levels):
        near = BlockAuthor(TileGrid(EDGE), AnyMaterial(), two_levels, handover=100.0)
        far = BlockAuthor(TileGrid(EDGE), AnyMaterial(), two_levels, handover=300.0)
        payload = two_levels.make((0, 0))

        def coverage(author):
            return author.assemble((0, 0), payload)[0].group.children[0].screenCoverage[0]
        assert coverage(near) > coverage(far)

    def test_the_author_makes_a_tile_through_the_generator(self, author):
        generator = GridTiles(TileGrid(EDGE), author, window=1)
        scene, nbytes = generator.generate((1, 1))
        assert scene.group.children and nbytes > 1_000_000
