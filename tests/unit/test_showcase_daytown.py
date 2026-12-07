"""The daytime buildings of ``oglc-bridge``: planned rows, walls that wear a bay by the metre, and the maps of a bay.  No GL."""
import numpy as np
import pytest

from OpenGLContext.bin.showcase import bridgemap, daytown


class TestRows:

    def test_blocks_stand_side_by_side_and_leave_the_gap_for_the_highway_clear(self):
        row = daytown.plan_row(1, -30.0, -1, -140.0, 140.0, gap=16.0)
        assert len(row) > 6
        for block in row:
            assert abs(block.x) - block.width / 2.0 >= 16.0 - 1e-6, 'no block reaches into the gap'
        left = [b for b in row if b.x < 0]
        assert max(b.x + b.width / 2.0 for b in left) <= -16.0 + 1e-6

    def test_the_fronts_are_on_the_line_and_the_bodies_go_away_from_it(self):
        north = daytown.plan_row(2, -30.0, -1, -100.0, 100.0, gap=16.0)
        south = daytown.plan_row(2, 26.0, 1, -100.0, 100.0, gap=16.0)
        assert all(b.z + b.depth / 2.0 <= -30.0 + 1e-6 for b in north)
        assert all(b.z - b.depth / 2.0 >= 26.0 - 1e-6 for b in south)

    def test_the_same_seed_plans_the_same_row_and_another_does_not(self):
        assert daytown.plan_row(3, 0.0, 1, -80.0, 80.0) == daytown.plan_row(3, 0.0, 1, -80.0, 80.0)
        assert daytown.plan_row(3, 0.0, 1, -80.0, 80.0) != daytown.plan_row(4, 0.0, 1, -80.0, 80.0)

    def test_a_blocks_height_is_whole_floors(self):
        block = daytown.Block(0, 0, 12, 12, 5, 'brick')
        assert block.height == pytest.approx(5 * 3.2)

    def test_towers_stand_between_the_distances_asked(self):
        towers = daytown.plan_towers(2, 12, 220.0, 800.0)
        assert len(towers) == 12
        assert all(215.0 <= np.hypot(t.x, t.z) <= 805.0 for t in towers)
        assert all(t.floors >= 20 for t in towers)


class TestWalls:

    def test_a_wall_faces_the_side_asked_whichever_way_its_ends_are_given(self):
        for a, b in (((0.0, 0.0), (10.0, 0.0)), ((10.0, 0.0), (0.0, 0.0))):
            for side in (5.0, -5.0):
                found = daytown.wall(a, b, 0.0, 9.0, (3.0, 3.0), (5.0, side))
                assert found.normals[0][2] == pytest.approx(np.sign(side))
                tri = found.indices.reshape(-1, 3)
                p = found.positions
                facing = np.cross(p[tri[0, 1]] - p[tri[0, 0]], p[tri[0, 2]] - p[tri[0, 0]])
                assert facing @ found.normals[0] > 0.0

    def test_texture_counts_bays_across_and_floors_from_the_top_down(self):
        found = daytown.wall((0.0, 0.0), (9.0, 0.0), 0.0, 6.4, (3.0, 3.2), (0.0, 5.0))
        assert found.texcoords[:, 0].max() == pytest.approx(3.0)
        assert found.texcoords[:, 1].max() == pytest.approx(2.0)
        top = found.positions[:, 1] == found.positions[:, 1].max()
        assert (found.texcoords[top][:, 1] == 0.0).all()

    def test_a_block_has_four_walls_facing_outward_and_a_roof_over_them(self):
        block = daytown.Block(10.0, 20.0, 12.0, 9.0, 4, 'concrete')
        walls, roof = daytown.block_geometry(block, base=0.15)
        assert len(walls) == 4
        for found in walls:
            mid = found.positions.mean(axis=0)
            assert (mid[[0, 2]] - [10.0, 20.0]) @ found.normals[0][[0, 2]] > 0.0
        assert roof.positions[:, 1].min() >= block.height


class TestBays:

    @pytest.mark.parametrize('kind', ['curtain', 'concrete', 'brick', 'plaster'])
    def test_a_bay_covers_its_size_at_the_resolution_asked_and_glass_is_smooth_and_not_metal(self, kind):
        maps, (width, height) = bridgemap.bay_tile(kind, 1, px_per_m=20.0)
        assert maps.base.shape == (round(height * 20.0), round(width * 20.0), 3)
        glass = maps.roughness < 0.1
        assert 0.1 < glass.mean() < 0.8, 'a window is a share of the wall'
        assert maps.metallic[glass].max() == 0.0

    def test_a_kind_it_does_not_know_is_refused(self):
        with pytest.raises(ValueError, match='curtain'):
            bridgemap.bay_tile('thatch')


class TestConcrete:

    def test_the_same_seed_makes_the_same_map_and_another_differs(self):
        one = bridgemap.weathered_concrete((2.4, 2.4), 20.0, 1)
        assert np.array_equal(one.base, bridgemap.weathered_concrete((2.4, 2.4), 20.0, 1).base)
        assert not np.array_equal(one.base, bridgemap.weathered_concrete((2.4, 2.4), 20.0, 2).base)

    def test_a_drip_darkens_a_column_for_streaks_down_and_a_row_for_streaks_across(self):
        down = bridgemap.weathered_concrete((4.8, 4.8), 20.0, 3, streaks='v', dirt=0.0, cracks=0).base.mean(axis=(2,))
        across = bridgemap.weathered_concrete((4.8, 4.8), 20.0, 3, streaks='u', dirt=0.0, cracks=0).base.mean(axis=(2,))
        assert down.mean(axis=0).std() > down.mean(axis=1).std()
        assert across.mean(axis=1).std() > across.mean(axis=0).std()

    def test_moss_and_a_dirty_foot_darken_the_bottom_of_a_pier_only(self):
        plain = bridgemap.weathered_concrete((2.4, 4.8), 20.0, 4, streaks='v', cracks=0)
        mossy = bridgemap.weathered_concrete((2.4, 4.8), 20.0, 4, streaks='v', cracks=0, foot=0.3, moss=0.3)
        rows = plain.base.shape[0]
        assert np.allclose(plain.base[: rows // 2], mossy.base[: rows // 2])
        assert mossy.base[-rows // 8:].mean() < plain.base[-rows // 8:].mean()

    def test_a_map_tiles_the_boards_are_a_whole_number_across(self):
        maps = bridgemap.weathered_concrete((2.4, 2.4), 20.0, 5)
        assert maps.base.shape[:2] == (48, 48)


class TestOtherGround:

    def test_the_highway_has_a_dashed_line_between_its_lanes_and_solid_lines_at_its_edges(self):
        maps = bridgemap.highway_asphalt(12.0, 24.0, 16.0, lanes=3)
        light = maps.base.mean(axis=2) > 0.3
        columns = light.mean(axis=0)
        assert columns[int(0.3 * 16)] > 0.25, 'the edge line is on most rows'
        lane_line = columns[int(4.0 * 16)]
        assert 0.05 < lane_line < 0.4, 'a dashed line is on a share of the rows'

    def test_paving_is_pale_and_warm_so_that_sun_on_it_bounces_a_warm_light(self):
        maps = bridgemap.paving((2.0, 1.0), 30.0, 1)
        mean = maps.base.reshape(-1, 3).mean(axis=0)
        assert mean[0] > mean[2] * 1.15 and mean.mean() > 0.3

    def test_grass_is_green(self):
        mean = bridgemap.grass_lawn((2.0, 2.0), 20.0, 1).base.reshape(-1, 3).mean(axis=0)
        assert mean[1] > mean[0] * 1.5 and mean[1] > mean[2] * 2.0
