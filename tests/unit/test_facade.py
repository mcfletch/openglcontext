"""Buildings as geometry: walls with openings, reveals, rooms behind the lit windows, slabs, balconies and roofs (no GL)."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import facade, interiors


@pytest.fixture(scope='module')
def atlas():
    return interiors.room_atlas(4, 3, 16)[1]


def build(atlas, floors=4, width=20.0, detail=2, seed=1, **style):
    kit = facade.FacadeKit(atlas)
    face = facade.Face((0.0, 0.0), (width, 0.0), floors)
    lit = kit.add_face(face, facade.WindowStyle(**style), np.random.default_rng(seed), detail)
    return kit, face, lit


def test_a_faces_outward_normal_is_the_across_vector_turned_a_quarter_about_up():
    face = facade.Face((0.0, 0.0), (10.0, 0.0), 3)
    assert np.allclose(face.across, (1, 0, 0)) and np.allclose(face.outward, (0, 0, 1))
    turned = facade.Face((0.0, 0.0), (0.0, -10.0), 3)
    assert np.allclose(turned.outward, (1, 0, 0))
    assert turned.width == pytest.approx(10.0) and turned.height == pytest.approx(10.2)


def test_face_points_are_along_up_and_out_from_its_corner():
    face = facade.Face((2.0, 3.0), (12.0, 3.0), 2, base=5.0)
    assert np.allclose(face.at(1.0, 2.0, 0.5), (3.0, 7.0, 3.5))
    assert face.at(np.zeros((4, 4)), np.zeros((4, 4)), np.zeros((4, 4))).shape == (4, 4, 3)


def test_quads_are_wound_to_face_their_normal_whichever_way_round_the_corners_come():
    batch = facade.QuadBatch()
    corners = np.array([[[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], [[0, 0, 0], [0, 1, 0], [1, 1, 0], [1, 0, 0]]], 'f8')
    batch.add(corners, np.zeros((2, 4, 2)), np.array([[0, 0, 1.0], [0, 0, 1.0]]))
    geometry = batch.geometry()
    p, i = geometry.positions, geometry.indices.reshape(-1, 3)
    for tri in i:
        assert np.cross(p[tri[1]] - p[tri[0]], p[tri[2]] - p[tri[0]])[2] > 0
    assert len(facade.QuadBatch().__dict__['_corners']) == 0 and facade.QuadBatch().geometry() is None


def test_an_opening_is_a_hole_in_the_wall_with_four_reveals_a_sill_and_a_room_or_a_pane(atlas):
    kit, _, lit = build(atlas)
    windows = kit.quads('reveal') // 4
    assert windows > 10
    assert kit.quads('glass') + int(lit.sum()) == windows, 'each window is a lit room or a dark pane'
    assert kit.quads('room') == 5 * int(lit.sum())
    assert kit.quads('frame') >= 5 * windows


def test_the_wall_leaves_the_openings_empty(atlas):
    kit, face, _ = build(atlas, floors=1, width=10.0, lit_floors=1.0)
    wall = kit.geometries()['wall']
    reveal = kit.geometries()['reveal']
    assert wall.positions[:, 2].max() == pytest.approx(0.0) and reveal.positions[:, 2].min() == pytest.approx(-0.22, abs=1e-6)
    area = 0.0
    p, i = wall.positions.astype('f8'), wall.indices.reshape(-1, 3)
    for tri in i:
        area += 0.5 * np.linalg.norm(np.cross(p[tri[1]] - p[tri[0]], p[tri[2]] - p[tri[0]]))
    openings = (kit.quads('reveal') // 4) * 1.9 * 1.7
    assert area == pytest.approx(10.0 * face.height - openings, rel=0.02)


def test_the_back_wall_of_a_room_is_behind_the_glass_by_the_room_s_depth(atlas):
    kit, _, _ = build(atlas, depth=(3.0, 5.0))
    rooms = kit.geometries()['room']
    assert -5.0 - 1e-5 <= rooms.positions[:, 2].min() < -2.99
    assert rooms.positions[:, 2].max() <= -0.22 + 1e-5


def test_the_texture_coordinates_of_a_room_stay_inside_the_atlas(atlas):
    kit, _, _ = build(atlas)
    uv = kit.geometries()['room'].texcoords
    assert uv.min() >= 0.0 and uv.max() <= 1.0


def test_lower_detail_builds_less(atlas):
    counts = [sum(len(b) for b in build(atlas, detail=d)[0].batches.values()) for d in (2, 1, 0)]
    assert counts[0] > counts[1] > counts[2]
    flat = build(atlas, detail=0)[0]
    assert flat.quads('reveal') == 0 and flat.quads('frame') == 0
    assert flat.geometries()['room'].positions[:, 2].max() == pytest.approx(0.0)


def test_a_window_state_comes_from_the_seed(atlas):
    one = build(atlas, seed=4)[0].geometries()
    again = build(atlas, seed=4)[0].geometries()
    other = build(atlas, seed=5)[0].geometries()
    assert np.array_equal(one['room'].positions, again['room'].positions)
    assert one['room'].positions.shape != other['room'].positions.shape or not np.array_equal(one['room'].positions, other['room'].positions)


def test_a_floor_with_lit_floors_off_has_few_rooms_and_one_with_them_on_has_many(atlas):
    few = build(atlas, lit_floors=0.0)[2].sum()
    many = build(atlas, lit_floors=1.0)[2].sum()
    assert many > 3 * max(few, 1)


def test_blank_columns_have_no_windows(atlas):
    assert build(atlas, blank=1.0)[0].quads('reveal') == 0


def test_a_face_with_no_ground_windows_has_none_on_its_lowest_storey(atlas):
    kit = facade.FacadeKit(atlas)
    kit.add_face(facade.Face((0, 0), (10, 0), 3), facade.WindowStyle(), np.random.default_rng(1), ground=False)
    reveal = kit.geometries()['reveal']
    assert reveal.positions[:, 1].min() >= 3.4 - 1e-6


def test_slabs_are_bands_a_little_proud_of_the_wall(atlas):
    kit = facade.FacadeKit(atlas)
    face = facade.Face((0, 0), (10, 0), 4)
    kit.add_slabs(face, facade.WindowStyle(slab_out=0.07))
    slab = kit.geometries()['slab']
    assert slab.positions[:, 2].max() == pytest.approx(0.07, abs=1e-6)
    assert kit.quads('slab') == 3 * 5
    every = facade.FacadeKit(atlas)
    every.add_slabs(face, facade.WindowStyle(), every=2)
    assert every.quads('slab') == 3 * 3


def test_balconies_stand_out_from_the_face_and_are_placed_on_the_floors_above_the_first(atlas):
    kit = facade.FacadeKit(atlas)
    face = facade.Face((0, 0), (20, 0), 4)
    made = kit.add_balconies(face, facade.WindowStyle(), np.random.default_rng(2), share=1.0, depth=1.2)
    assert made == 3 * 5
    assert kit.geometries()['slab'].positions[:, 1].min() >= 3.4 - 0.12 - 1e-6
    assert kit.geometries()['metal'].positions[:, 2].max() == pytest.approx(1.2, abs=1e-6)
    assert facade.FacadeKit(atlas).add_balconies(face, facade.WindowStyle(), np.random.default_rng(2), share=0.0) == 0


def test_a_fire_escape_has_a_landing_at_each_floor_and_a_flight_between(atlas):
    kit = facade.FacadeKit(atlas)
    kit.add_fire_escape(facade.Face((0, 0), (20, 0), 4), 5.0, facade.WindowStyle())
    metal = kit.geometries()['metal']
    assert metal.positions[:, 1].max() >= 4 * 3.4 + 0.9
    assert metal.positions[:, 2].min() >= -1e-6 and metal.positions[:, 2].max() <= 1.0 + 1e-6


def test_a_roof_has_a_membrane_a_parapet_round_it_and_plant(atlas):
    kit = facade.FacadeKit(atlas)
    kit.add_roof((0.0, 0.0), (20.0, 14.0), 12.0, np.random.default_rng(3), parapet=1.0, plant=0.0)
    parts = kit.geometries()
    assert parts['roof'].positions[:, 1].min() == pytest.approx(12.0)
    assert parts['wall'].positions[:, 1].max() == pytest.approx(12.9)
    assert abs(parts['wall'].positions[:, 0]).max() == pytest.approx(10.0)
    assert set(parts) == {'roof', 'wall'}
    planted = facade.FacadeKit(atlas)
    planted.add_roof((0.0, 0.0), (20.0, 14.0), 12.0, np.random.default_rng(3), parapet=1.0, plant=2.0)
    assert {'plant', 'metal'} & set(planted.geometries())
    assert planted.geometries()['roof'].positions[:, 1].min() == pytest.approx(12.0)
    bare = facade.FacadeKit(atlas)
    bare.add_roof((0, 0), (20, 14), 12.0, np.random.default_rng(3), parapet=0.0, plant=0.0)
    assert set(bare.geometries()) == {'roof'}


def test_every_normal_is_a_unit_vector_and_every_index_is_in_range(atlas):
    kit, face, _ = build(atlas)
    kit.add_slabs(face, facade.WindowStyle())
    kit.add_roof((10, -5), (20, 10), 14.0, np.random.default_rng(1))
    for role, geometry in kit.geometries().items():
        assert np.allclose(np.linalg.norm(geometry.normals, axis=1), 1.0, atol=1e-5), role
        assert geometry.indices.max() < len(geometry.positions) and len(geometry.indices) % 6 == 0
        assert geometry.tangents.shape == (len(geometry.positions), 4) and np.isfinite(geometry.tangents).all()


def test_a_wall_tiles_at_the_stated_length(atlas):
    kit = facade.FacadeKit(atlas)
    kit.add_face(facade.Face((0, 0), (20, 0), 2), facade.WindowStyle(tile=2.0, blank=1.0), np.random.default_rng(1))
    wall = kit.geometries()['wall']
    assert wall.texcoords[:, 0].max() == pytest.approx(10.0)
    assert wall.texcoords[:, 1].min() == pytest.approx(-6.8 / 2.0)


def test_a_face_turned_about_the_vertical_is_the_same_face_turned():
    plain = facade.Face((0, 0), (10, 0), 2)
    turned = facade.Face((0, 0), (0, -10), 2)
    assert np.allclose(turned.at(3.0, 1.0, 2.0), (2.0, 1.0, -3.0))
    assert np.allclose(plain.at(3.0, 1.0, 2.0), (3.0, 1.0, 2.0))


def test_a_flat_face_is_one_wall_with_a_quad_for_each_window_in_front_of_it(atlas):
    kit, face, lit = build(atlas, detail=-1, floors=3, width=12.0, blank=0.0)
    assert kit.quads('wall') == 1
    assert kit.quads('reveal') == kit.quads('frame') == 0
    assert kit.quads('glass') + kit.quads('room') == 3 * 3 and kit.quads('room') == int(lit.sum())
    for role in ('glass', 'room'):
        assert kit.geometries()[role].positions[:, 2].min() > 0.0, 'in front of the wall, which has no openings to sit behind'


def test_every_detail_draws_the_same_windows_from_the_same_seed(atlas):
    lit = [build(atlas, detail=d, seed=9, lit_floors=0.6)[2] for d in (2, 1, 0, -1)]
    assert all(np.array_equal(lit[0], other) for other in lit[1:])
    states = []
    for d in (2, 1, 0, -1):
        rng = np.random.default_rng(9)
        facade.FacadeKit(atlas).add_face(facade.Face((0, 0), (20, 0), 4), facade.WindowStyle(), rng, d)
        states.append(rng.bit_generator.state['state']['state'])
    assert len(set(states)) == 1, 'the stream a face takes does not depend on how much of it is built'


def test_the_levels_build_fewer_quads_each(atlas):
    counts = [sum(len(b) for b in build(atlas, detail=d)[0].batches.values()) for d in (2, 1, 0, -1)]
    assert counts[0] > counts[1] > counts[2] > counts[3]


def test_front_only_slabs_are_one_band_a_floor(atlas):
    kit = facade.FacadeKit(atlas)
    kit.add_slabs(facade.Face((0, 0), (10, 0), 4), facade.WindowStyle(), front_only=True)
    assert kit.quads('slab') == 5
    assert np.allclose(kit.geometries()['slab'].normals, (0, 0, 1))


def test_a_flat_roof_takes_the_draws_of_a_full_one_and_builds_less(atlas):
    made = {}
    for detail in (2, -1):
        kit, rng = facade.FacadeKit(atlas), np.random.default_rng(3)
        kit.add_roof((0.0, 0.0), (30.0, 20.0), 12.0, rng, parapet=1.0, plant=3.0, detail=detail)
        made[detail] = (sum(len(b) for b in kit.batches.values()), rng.bit_generator.state['state']['state'])
    assert made[-1][0] < made[2][0] and made[-1][1] == made[2][1]
    parapet = facade.FacadeKit(atlas)
    parapet.add_roof((0.0, 0.0), (30.0, 20.0), 12.0, np.random.default_rng(3), parapet=1.0, plant=0.0, detail=-1)
    assert parapet.quads('wall') == 4 and parapet.quads('roof') == 1


def test_replay_gives_each_build_the_stream_as_it_was_and_leaves_it_where_one_build_would(atlas):
    rng = np.random.default_rng(11)
    expected = np.random.default_rng(11)
    first = expected.random(5)
    after = expected.bit_generator.state
    seen = []
    for each in facade.replay(rng, 3):
        seen.append(each.random(5))
    assert all(np.array_equal(first, part) for part in seen)
    assert rng.bit_generator.state == after
    assert list(facade.replay(np.random.default_rng(1), 0)) == []
