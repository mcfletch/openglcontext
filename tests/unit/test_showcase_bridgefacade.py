"""The facades of ``oglc-bridge``: quads and boxes, walls with openings, reveals and glass, roofs, the wall's maps and the styled buildings of the town.  No GL."""
import numpy as np
import pytest

from OpenGLContext.bin.showcase import bridgefacade as facade
from OpenGLContext.bin.showcase import daytown
from OpenGLContext.bin.showcase.materials import Materials

STYLE = facade.STYLES['brick']


def faces_outward(geometry):
    """Whether every triangle's winding agrees with its vertex normal."""
    tri = geometry.indices.reshape(-1, 3)
    p = geometry.positions.astype('f8')
    wound = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
    return bool((np.sum(wound * geometry.normals[tri[:, 0]], axis=1) > 0.0).all())


class TestPieces:

    def test_a_quad_is_wound_to_face_its_normal_whichever_way_round_its_corners_go(self):
        corners = np.array([[[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]], 'f8')
        uv = np.zeros((1, 4, 2))
        for order in (slice(None), slice(None, None, -1)):
            for normal in ((0, 0, 1), (0, 0, -1)):
                assert faces_outward(facade.quads(corners[:, order], normal, uv[:, order]))

    def test_boxes_have_six_faces_each_facing_out_and_the_size_asked(self):
        found = facade.boxes(np.array([[1.0, 2.0, 3.0], [5.0, 0.0, 0.0]]), np.array([[2.0, 4.0, 1.0], [1.0, 1.0, 1.0]]))
        assert len(found.indices) == 2 * 12 * 3
        assert faces_outward(found)
        one = facade.boxes(np.array([[1.0, 2.0, 3.0]]), np.array([[2.0, 4.0, 1.0]])).positions
        assert np.allclose(one.max(axis=0) - one.min(axis=0), (2.0, 4.0, 1.0))
        assert np.allclose((one.max(axis=0) + one.min(axis=0)) / 2.0, (1.0, 2.0, 3.0))

    def test_no_quads_make_an_empty_mesh(self):
        assert len(facade.quads(np.zeros((0, 4, 3)), (0, 0, 1), np.zeros((0, 4, 2))).indices) == 0


class TestWall:

    def build(self, length=9.6, floors=3, seed=1, **options):
        kit = facade.FacadeKit()
        found = facade.build_wall(kit, STYLE, length, floors, np.random.default_rng(seed), **options)
        return kit, found

    def test_every_bay_of_every_floor_has_an_opening(self):
        _kit, found = self.build(9.6, 3)
        assert found == {'openings': 9, 'bays': 3}

    def test_the_wall_fills_its_extent_and_leaves_the_openings_open(self):
        kit, _ = self.build(9.6, 3)
        wall = np.concatenate([g.positions for g in kit.parts['wall:brick']])
        face = wall[np.isclose(wall[:, 2], 0.0)]
        assert face[:, 0].min() == pytest.approx(0.0) and face[:, 0].max() == pytest.approx(9.6)
        assert face[:, 1].max() == pytest.approx(3 * STYLE.floor)
        # an upper window's centre is in the opening: no wall triangle of the face covers it
        cx, cy = 1.6, STYLE.floor + STYLE.sill + 0.5
        for geometry in kit.parts['wall:brick']:
            tri = geometry.indices.reshape(-1, 3)
            for t in tri:
                xs, ys = geometry.positions[t, 0], geometry.positions[t, 1]
                assert not (xs.min() < cx < xs.max() and ys.min() < cy < ys.max())

    def test_the_reveals_face_into_the_opening_and_the_glass_sits_behind_the_wall(self):
        kit, _ = self.build(6.4, 2, shop=False)
        glass = kit.parts['glass_room'][0]
        assert np.allclose(glass.positions[:, 2], -facade.REVEAL)
        reveals = np.concatenate([g.positions for g in kit.parts['sill']])
        assert reveals[:, 2].min() <= -facade.REVEAL + 1e-6

    def test_the_ground_floor_is_a_shopfront_with_its_own_glass_and_a_fascia(self):
        kit, _ = self.build(9.6, 2, shop=True)
        assert 'glass_shop' in kit.parts and any(name.startswith('fascia:') for name in kit.parts)
        plain, _ = self.build(9.6, 2, shop=False)
        assert 'glass_shop' not in plain.parts

    def test_mid_detail_leaves_out_the_frames_sills_and_balconies(self):
        mid, _ = self.build(9.6, 4, detail='mid')
        full, _ = self.build(9.6, 4, detail='full')
        assert not any(name.startswith('frame:') for name in mid.parts)
        assert any(name.startswith('frame:') for name in full.parts)
        count = lambda kit: sum(len(g.indices) for parts in kit.parts.values() for g in parts)  # noqa: E731 a one-use lambda
        assert count(full) > 1.5 * count(mid)

    def test_the_same_seed_builds_the_same_wall_and_another_does_not(self):
        def triangles(seed):
            kit, _ = self.build(12.8, 5, seed)
            return sum(len(g.indices) for parts in kit.parts.values() for g in parts)
        assert triangles(1) == triangles(1)
        assert any(triangles(1) != triangles(seed) for seed in range(2, 8))

    def test_a_plain_wall_is_one_sheet_to_the_cornice(self):
        kit = facade.FacadeKit()
        facade.plain_wall(kit, STYLE, 8.0, 4)
        assert len(kit.parts['wall:brick'][0].indices) == 6
        assert kit.parts['wall:brick'][0].texcoords[:, 1].max() == pytest.approx(4.0)


class TestRoofs:

    def test_a_hipped_roof_rises_to_a_ridge_over_the_building_and_has_chimneys(self):
        kit = facade.FacadeKit()
        facade.build_roof(kit, STYLE, 16.0, 10.0, 0.0, np.random.default_rng(1))
        roof = np.concatenate([g.positions for g in kit.parts['roof_tile:brick']])
        assert roof[:, 1].max() == pytest.approx(10.0 * 0.3)
        assert roof[:, 0].max() >= 8.0 and 'chimney' in kit.parts

    def test_a_flat_roof_has_a_tank_on_legs_and_aerials(self):
        kit = facade.FacadeKit()
        facade.build_roof(kit, facade.STYLES['concrete'], 30.0, 20.0, 0.0, np.random.default_rng(2))
        assert {'roof_flat', 'tank', 'metal_dark', 'metal_light', 'plant'} <= set(kit.parts)


class TestMaps:

    def test_the_wall_tile_is_two_bays_wide_and_a_floor_high(self):
        maps = facade.wall_maps(STYLE, 1, 30.0)
        assert maps.base.shape == (round(STYLE.floor * 30.0), round(2 * STYLE.bay * 30.0), 3)
        assert np.isfinite(maps.base).all() and 0.0 <= maps.base.min() and maps.base.max() <= 1.0

    @pytest.mark.parametrize('name', sorted(facade.STYLES))
    def test_every_style_makes_a_wall(self, name):
        style = facade.STYLES[name]
        maps = facade.wall_maps(style, 2, 24.0)
        assert maps.height.shape == maps.roughness.shape == maps.base.shape[:2]

    def test_the_wall_is_stained_below_each_sill(self):
        style = facade.STYLES['render_cream']
        maps = facade.wall_maps(style, 3, 40.0)
        row = lambda metres: int(metres * 40.0)  # noqa: E731 a one-use lambda
        column = int(0.5 * style.bay * 40.0)
        below = row(style.floor - style.sill + 0.3)
        under = maps.base[below, column - 12:column + 12].mean()
        away = maps.base[below, int(0.3 * 40.0) - 4:int(0.3 * 40.0) + 4].mean()
        above = maps.base[row(style.floor - style.sill - 0.5), column - 12:column + 12].mean()
        assert under < away and under < above

    def test_the_atlas_holds_eight_rooms(self):
        atlas = facade.interior_atlas(3)
        assert atlas.size == (96 * 4, 128 * 2)


@pytest.fixture(scope='module')
def town():
    blocks = [daytown.Block(0.0, 40.0, 16.0, 12.0, 4, 'brick', 0, 'brick'), daytown.Block(30.0, 40.0, 13.0, 12.0, 5, 'plaster', 1, 'render_cream')]
    return daytown.DayTown(Materials(), blocks, detail=0.25)


class TestStyledBlocks:

    def test_a_styled_block_is_walls_with_openings_glass_and_a_roof(self, town):
        assert len(town.nodes) > 10
        counts = [len(node.geometry.indices) // 3 for node in town.nodes]
        assert sum(counts) > 3000

    def test_a_styled_block_is_as_tall_as_its_floors_of_its_style(self):
        block = daytown.Block(0.0, 0.0, 12.0, 12.0, 5, 'brick', 0, 'stone')
        assert block.height == pytest.approx(5 * facade.STYLES['stone'].floor)

    def test_the_planned_row_with_styles_picks_only_from_them(self):
        row = daytown.plan_row(7, -30.0, -1, -100.0, 100.0, gap=16.0, styles=('brick', 'stone'))
        assert {b.style for b in row} <= {'brick', 'stone'} and len({b.style for b in row}) == 2

    def test_awnings_are_two_sided_and_walls_are_not(self, town):
        solid = {node.geometry.solid for node in town.nodes}
        assert solid == {True, False}
