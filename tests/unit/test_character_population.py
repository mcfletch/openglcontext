"""A population of figures: each at its own point in its own clip, walkers on routes, and the figures the level of detail leaves alone.

No GL: the crowds pose in NumPy, and the tests read the tracks, the nodes and the meshes' pose versions.
"""
import math

import numpy as np
import pytest

from OpenGLContext import entropy
from OpenGLContext.character.animationlod import AnimationLOD, PoseSchedule, ViewCone
from OpenGLContext.character.model import CharacterModel
from OpenGLContext.character.population import Population
from OpenGLContext.character.routes import Route
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from OpenGLContext.scenegraph.basenodes import Transform
from tests.unit._character_assets import character_glb

EYE = (0.0, 1.7, 0.0)


@pytest.fixture(autouse=True)
def seeded():
    entropy.reseed(11)
    yield
    entropy.forget()


@pytest.fixture(scope='module')
def document():
    return parse_gltf(character_glb())


def figure(document, x=0.0, z=-3.0):
    model = CharacterModel(load_gltf(document=document))
    node = Transform(translation=(x, 0.0, z), children=[model.group])
    return model, node


def versions(model):
    return [mesh.skin_version for skin, _s, _b, _m in model.mixer._skin_plans for mesh in skin.meshes]


def near_lod():
    return AnimationLOD(bands=((10.0, 0.0), (40.0, 5.0)), margin=0.0)


class TestStanding:

    def test_a_figure_plays_its_clip_from_its_offset_at_its_rate(self, document):
        model, node = figure(document)
        population = Population()
        row = population.add_idle(model, node, 'raise', offset=0.25, rate=0.5)
        population.update(0.0)
        duration = model.mixer.clips['raise'].duration
        assert population._tracks[row].time == pytest.approx(0.25 % duration)
        population.update(1.0)
        assert population._tracks[row].time == pytest.approx((0.25 + 0.5) % duration)

    def test_the_clock_wraps_with_the_clip(self, document):
        model, node = figure(document)
        population = Population()
        row = population.add_idle(model, node, 'raise')
        for _ in range(7):
            population.update(0.9)
        assert 0.0 <= population._tracks[row].time < model.mixer.clips['raise'].duration

    def test_every_figure_is_posed_in_the_first_update_whatever_its_rate(self, document):
        figures = [figure(document, x=float(i)) for i in range(4)]
        population = Population(lod=near_lod(), schedule=PoseSchedule(seed=1))
        for model, node in figures:
            population.add_idle(model, node, 'raise')
        before = [versions(model) for model, _node in figures]
        assert population.update(1 / 60.0, eye=(0.0, 1.7, 30.0)) == 4
        assert all(versions(model) != old for (model, _node), old in zip(figures, before))

    def test_a_standing_figure_keeps_its_node_where_the_scene_put_it(self, document):
        model, node = figure(document, x=2.0, z=-5.0)
        node.rotation = (0.0, 1.0, 0.0, 1.3)
        population = Population()
        population.add_idle(model, node, 'raise')
        population.advance(3.0)
        assert tuple(node.translation) == (2.0, 0.0, -5.0) and tuple(node.rotation) == (0.0, 1.0, 0.0, pytest.approx(1.3))

    def test_the_model_is_set_to_write_back_only_the_joints_something_reads(self, document):
        model, node = figure(document)
        Population().add_idle(model, node, 'raise')
        assert model.mixer.pose_write == 'exposed'

    def test_an_overlay_plays_over_the_bones_it_is_given(self, document):
        model, node = figure(document)
        population = Population()
        population.add_idle(model, node, 'raise', overlays={'phone': ('kick', ('rightUpperLeg',))})
        layer = next(each for each in model.mixer.layers if each.name == 'phone')
        assert layer.tracks[0].clip is model.mixer.clips['kick'] and layer.mask


class TestTheLevelOfDetail:

    def test_a_near_figure_is_posed_in_every_frame(self, document):
        model, node = figure(document, z=-3.0)
        population = Population(lod=near_lod(), schedule=PoseSchedule(seed=2))
        population.add_idle(model, node, 'raise')
        population.update(1 / 60.0, eye=EYE)
        seen = versions(model)
        for _ in range(5):
            population.update(1 / 60.0, eye=EYE)
            assert versions(model) != seen
            seen = versions(model)

    def test_a_figure_beyond_the_last_band_keeps_its_pose_and_its_pose_version(self, document):
        model, node = figure(document, z=-200.0)
        population = Population(lod=near_lod(), schedule=PoseSchedule(seed=3))
        row = population.add_idle(model, node, 'raise')
        population.update(1 / 60.0, eye=EYE)
        seen, held = versions(model), population._tracks[row].time
        for _ in range(30):
            assert population.update(1 / 60.0, eye=EYE) == 0
        assert versions(model) == seen and population._tracks[row].time == held

    def test_a_frozen_figure_is_at_the_right_point_of_its_clip_when_it_is_posed_again(self, document):
        model, node = figure(document, z=-200.0)
        population = Population(lod=near_lod(), schedule=PoseSchedule(seed=4))
        row = population.add_idle(model, node, 'raise', offset=0.1)
        population.update(0.0, eye=EYE)
        for _ in range(100):
            population.update(0.05, eye=EYE)
        node.translation = (0.0, 0.0, -3.0)
        population.places[row] = (0.0, -3.0)
        assert population.update(0.05, eye=EYE) == 1
        duration = model.mixer.clips['raise'].duration
        assert population._tracks[row].time == pytest.approx((0.1 + population.clock) % duration)

    def test_a_figure_out_of_the_view_is_not_posed(self, document):
        behind, node = figure(document, z=5.0)
        population = Population(lod=near_lod(), schedule=PoseSchedule(seed=5))
        population.add_idle(behind, node, 'raise')
        view = ViewCone.from_camera(EYE, (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), math.radians(60.0), 16 / 9)
        population.update(1 / 60.0, eye=EYE, view=view)
        assert population.update(1 / 60.0, eye=EYE, view=view) == 0
        assert population.frozen(EYE, view) == 1

    def test_a_budget_limits_the_poses_of_a_frame(self, document):
        population = Population(lod=near_lod(), schedule=PoseSchedule(seed=6, budget=2))
        for k in range(6):
            model, node = figure(document, x=float(k))
            population.add_idle(model, node, 'raise')
        population.update(1 / 60.0, eye=EYE)
        for _ in range(8):
            assert population.update(1 / 60.0, eye=EYE) == 2


def walkers_population(document, pace=1.4, lod=None, count=1):
    population = Population(routes=[Route([(0.0, -10.0), (0.0, -100.0)])], lod=lod, schedule=PoseSchedule(seed=7))
    cast = []
    for k in range(count):
        model, node = figure(document, x=0.0, z=-10.0 - 10.0 * k)
        row = population.add_walker(model, node, 0, walk='kick', idle='raise', stride=1.0, pace=pace, station=10.0 * k + 5.0, offset=0.3 * k)
        cast.append((model, node, row))
    return population, cast


class TestWalkers:

    def test_a_walker_s_node_follows_where_it_walks_and_faces_the_way_it_goes(self, document):
        population, [(_model, node, row)] = walkers_population(document)
        for _ in range(120):
            population.update(1 / 60.0)
        walker = population._walker_of[row]
        assert np.allclose([node.translation[0], node.translation[2]], population.walkers.position[walker])
        assert node.translation[2] < -10.0
        turn = (node.rotation[1] * node.rotation[3] - population.walkers.heading[walker] - population.facing + math.pi) % (2 * math.pi) - math.pi
        assert abs(turn) < 1e-6

    def test_a_walker_walking_toward_minus_z_faces_minus_z_when_its_figure_faces_minus_z_at_rest(self, document):
        population, [(_model, node, row)] = walkers_population(document)
        population.update(1 / 60.0)
        angle = node.rotation[1] * node.rotation[3]
        assert math.cos(angle) > 0.99, 'the node is not turned about y'

    def test_the_walk_clip_plays_at_the_rate_that_puts_the_feet_where_the_ground_goes_by(self, document):
        """Ground speed is pace * weight, and the clip clock runs at pace / stride, so the feet carry the body at the ground speed."""
        population, [(model, node, row)] = walkers_population(document, pace=1.4)
        for _ in range(60):
            population.update(1 / 60.0)
        gait = population._gaits[row]
        z0, t0 = node.translation[2], population.walk_clock[row]
        for _ in range(60):
            population.update(1 / 60.0)
        ground = (z0 - node.translation[2])
        clock = population.walk_clock[row] - t0
        assert ground == pytest.approx(1.4 * float(population.walkers.moving[0]) * 1.0, abs=0.02)
        assert clock * population.stride[row] == pytest.approx(ground / float(population.walkers.moving[0]), abs=0.03)
        assert gait.walk.weight == pytest.approx(float(population.walkers.moving[0]))

    def test_the_walk_clip_is_posed_at_the_clock_of_the_distance(self, document):
        population, [(model, _node, row)] = walkers_population(document)
        for _ in range(45):
            population.update(1 / 60.0)
        gait = population._gaits[row]
        walking = gait.walk.tracks[0]
        assert walking.time == pytest.approx(population.walk_clock[row] % walking.duration)

    def test_walkers_with_different_offsets_are_at_different_points_of_the_idle_underneath(self, document):
        population, cast = walkers_population(document, count=3)
        population.update(0.0)
        times = {round(population._gaits[row].idle.tracks[0].time, 6) for _m, _n, row in cast}
        assert len(times) == 3

    def test_a_frozen_walker_walks_in_the_state_and_is_not_written_to_its_node(self, document):
        lod = AnimationLOD(bands=((30.0, 0.0),), margin=0.0)
        population = Population(routes=[Route([(0.0, -10.0), (0.0, -200.0)])], lod=lod, schedule=PoseSchedule(seed=7))
        placed = []
        for station in (5.0, 60.0):
            model, node = figure(document)
            row = population.add_walker(model, node, 0, walk='kick', idle='raise', stride=1.0, pace=1.4, station=station)
            placed.append((model, node, row))
        population.update(1 / 60.0, eye=EYE)
        (near_model, near_node, _near), (far_model, far_node, far) = placed
        held, seen = tuple(far_node.translation), versions(far_model)
        start = float(population.walkers.position[population._walker_of[far], 1])
        for _ in range(240):
            population.update(1 / 60.0, eye=EYE)
        assert tuple(far_node.translation) == held and versions(far_model) == seen
        assert float(population.walkers.position[population._walker_of[far], 1]) < start - 1.0, 'it walked in the state'
        assert near_node.translation[2] < -14.0

    def test_advance_walks_the_walkers_and_poses_everyone_once_where_they_are(self, document):
        population, [(model, node, _row)] = walkers_population(document, pace=1.5)
        before = versions(model)
        assert population.advance(4.0) == 1
        assert -22.0 < node.translation[2] < -14.0 and versions(model) != before

    def test_a_walker_needs_a_stride_above_zero(self, document):
        model, node = figure(document)
        population = Population(routes=[Route([(0, 0), (0, -10)])])
        with pytest.raises(ValueError):
            population.add_walker(model, node, 0, walk='kick', idle='raise', stride=0.0)

    def test_figures_of_one_build_share_a_crowd(self, document):
        population, _cast = walkers_population(document, count=3)
        assert len(population.crowds) == 1 and len(next(iter(population.crowds.values()))) == 3


class TestBuilds:

    def test_figures_of_one_document_are_one_build_and_a_body_of_other_proportions_is_another(self, document):
        from OpenGLContext.character.population import build_key
        first, second = figure(document)[0], figure(document)[0]
        assert build_key(first.mixer) == build_key(second.mixer)
        wider = figure(document)[0]
        skin = wider.mixer._skin_plans[0]
        skin[2][...] = np.asarray(skin[2]) * 1.5
        assert build_key(wider.mixer) != build_key(first.mixer)

    def test_a_population_poses_figures_of_two_builds_in_a_crowd_each(self, document):
        population = Population()
        for scale in (1.0, 1.0, 1.5):
            model, node = figure(document)
            if scale != 1.0:
                bind = model.mixer._skin_plans[0][2]
                bind[...] = np.asarray(bind) * scale
            population.add_idle(model, node, 'raise')
        assert sorted(len(crowd) for crowd in population.crowds.values()) == [1, 2]


class TestRowQueries:

    def test_a_walker_is_driven_and_has_a_walker_index(self, document):
        population, [(_model, _node, row)] = walkers_population(document)
        assert population.is_driven(row)
        assert list(population.driven_rows()) == [row]
        assert population.walker_of(row) == 0

    def test_a_standing_figure_is_not_driven_and_has_no_walker(self, document):
        model, node = figure(document)
        population = Population()
        row = population.add_idle(model, node, 'raise')
        assert not population.is_driven(row) and not population.is_carried(row)
        assert len(population.driven_rows()) == 0
        assert population.walker_of(row) == -1

    def test_a_rider_with_no_route_is_carried_and_a_routed_one_is_driven(self, document):
        rides = TestRiders()
        _p, _m, _n, _w, carried = rides.rider(document)
        assert _p.is_carried(carried) and not _p.is_driven(carried)
        driven_population, _m, _n, _w, driven = rides.rider(document, route=0)
        assert driven_population.is_driven(driven) and not driven_population.is_carried(driven)

    def test_track_is_the_track_the_figure_plays_its_clip_on(self, document):
        model, node = figure(document)
        population = Population()
        row = population.add_idle(model, node, 'raise', offset=0.25)
        population.update(0.0)
        assert population.track(row) is model.mixer.layer('base').tracks[0]
        assert population.track(row).time == pytest.approx(0.25 % model.mixer.clips['raise'].duration)


class TestRiders:

    def rider(self, document, route=None, y=0.3):
        model, node = figure(document, x=0.0, z=-10.0)
        node.translation = (0.0, y, -10.0)
        wheels = [Transform(), Transform()]
        population = Population(routes=[Route([(0.0, -10.0), (0.0, -300.0)])], schedule=PoseSchedule(seed=8), ground=lambda x, z: np.zeros(len(x)))
        row = population.add_rider(model, node, base='raise', pedal='kick', legs=('rightUpperLeg',), wheels=wheels, wheel_radius=0.5,
                                   period=1.0, metres_a_turn=4.0, route=route, pace=5.0)
        return population, model, node, wheels, row

    def test_a_vehicle_moved_by_something_else_turns_its_wheels_and_pedals_by_the_distance_it_goes(self, document):
        population, model, node, wheels, row = self.rider(document)
        node.translation = (0.0, 0.3, -10.0)
        population.update(0.0)
        for step in range(1, 5):
            node.translation = (0.0, 0.3, -10.0 - float(step))
            population.update(0.1)
        rider = population._riders[row]
        assert population.travel[row] == pytest.approx(4.0)
        assert min(rider.pedalling.time, 1.0 - rider.pedalling.time) == pytest.approx(0.0, abs=1e-6), 'four metres is one turn of the pedals'
        assert wheels[0].rotation[3] == pytest.approx((-4.0 / 0.5) % (2 * math.pi), abs=1e-9)
        assert tuple(wheels[0].rotation[:3]) == (1.0, 0.0, 0.0)

    def test_a_vehicle_that_has_stopped_has_its_pedals_stilled(self, document):
        population, model, node, _wheels, _row = self.rider(document)
        node.translation = (0.0, 0.3, -12.0)
        population.update(0.1)
        node.translation = (0.0, 0.3, -13.0)
        population.update(0.1)
        assert model.mixer.layer('pedal').weight == 1.0
        population.update(0.1)
        assert model.mixer.layer('pedal').weight == 0.0

    def test_a_rider_on_a_route_rides_it_at_its_pace_at_the_height_its_node_has(self, document):
        population, _model, node, _wheels, row = self.rider(document, route=0, y=0.3)
        for _ in range(180):
            population.update(1 / 60.0)
        assert node.translation[2] < -10.0 - 5.0 * 2.0
        assert node.translation[1] == pytest.approx(0.3)
        assert population.travel[row] == pytest.approx(abs(node.translation[2] + 10.0), abs=0.05)

    def test_the_pedals_are_an_additive_layer_over_the_legs(self, document):
        _population, model, _node, _wheels, _row = self.rider(document)
        layer = model.mixer.layer('pedal')
        assert layer.additive and layer.mask and layer.tracks[0].clip is model.mixer.clips['kick']
