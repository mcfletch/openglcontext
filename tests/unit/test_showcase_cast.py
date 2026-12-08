"""The showcase's cast: who plays what, the walkers' feet on the ground, and the scenes' routes keeping clear of what stands in the way.

The figures are the roster's, generated into the content directory; the tests that need them skip where they are not there.
"""
import math

import numpy as np
import pytest

from OpenGLContext.bin.showcase.assets import figures, kit, people
from OpenGLContext.bin.showcase.cast import PHONE_ARM, Cast, routes_of
from OpenGLContext.character.routes import Route
from OpenGLContext.scenegraph.basenodes import Transform

pytestmark = pytest.mark.skipif(not figures.present(), reason='the roster of figures is not generated (python -m OpenGLContext.bin.showcase.assets.figures)')

ROUTES = routes_of({'path': ((0.0, -4.0), (0.0, -60.0)), 'road lane': ((-40.0, -8.0), (40.0, -8.0))})


def placed(asset, x, z, yaw=0.0, y=0.0):
    asset.translation = (x, y, z)
    asset.rotation = (0.0, 1.0, 0.0, yaw)
    return asset


def clips_of(asset):
    return {layer.name: [track.clip.name for track in layer.tracks] for layer in asset.model.mixer.layers if layer.tracks}


class TestWhoPlaysWhat:

    @pytest.mark.parametrize('activity, clip', [('stand', 'Idle_Loop'), ('wait', 'Idle_Talking_Loop'), ('phone', 'Idle_Talking_Loop'), ('sit', 'Sitting_Idle_Loop')])
    def test_a_figure_plays_the_clip_of_what_it_is_doing(self, activity, clip):
        cast = Cast(ROUTES)
        asset = placed(people.pedestrian(1, activity), 5.0, -20.0)
        cast.adopt([asset])
        assert clips_of(asset)['base'] == [clip]

    def test_a_phone_call_holds_the_right_arm_to_the_ear_over_the_idle(self):
        cast = Cast(ROUTES)
        asset = placed(people.pedestrian(2, 'phone'), 5.0, -20.0)
        cast.adopt([asset])
        assert clips_of(asset)['phone'] == ['Phone_Ear']
        slot = {n: asset.model.mixer.rig.slot_of[asset.model.humanoid.node(b)] for b, n in (('rightUpperArm', 0), ('rightLowerArm', 1))}
        pose = asset.model.mixer.pose()
        weights = {}
        for layer in asset.model.mixer.layers:
            if layer.tracks:
                asset.model.mixer._apply_layer(layer, pose, weights)
        for bone, quaternion in PHONE_ARM.items():
            got = pose[1][asset.model.mixer.rig.slot_of[asset.model.humanoid.node(bone)]]
            assert abs(float(np.dot(got, quaternion))) == pytest.approx(1.0, abs=1e-3)
        assert slot

    def test_every_third_seat_talks_and_the_others_sit_quietly(self):
        cast = Cast(ROUTES)
        seats = [placed(people.pedestrian(k, 'sit'), 3.0 * k, -20.0) for k in range(1, 7)]
        cast.adopt(seats)
        names = [clips_of(seat)['base'][0] for seat in seats]
        assert names.count('Sitting_Talking_Loop') == 2 and names.count('Sitting_Idle_Loop') == 4

    def test_no_two_figures_are_at_the_same_point_of_their_clip(self):
        cast = Cast(ROUTES)
        rows = [cast.add(placed(people.pedestrian(k, 'stand'), 2.0 * k, -20.0)) for k in range(1, 7)]
        offsets = {round(float(cast.population.offset[r]), 6) for r in rows}
        rates = {round(float(cast.population.rate[r]), 6) for r in rows}
        assert len(offsets) == 6 and len(rates) == 6 and all(0.92 <= r <= 1.08 for r in rates)

    def test_a_mannequin_with_no_model_is_not_in_the_cast(self):
        cast = Cast(ROUTES)
        asset = kit.Asset()
        asset.activity = 'stand'
        assert cast.adopt([asset]) == 0 and len(cast) == 0

    def test_a_walker_walks_the_nearest_route_and_one_with_no_route_near_stands(self):
        cast = Cast(ROUTES)
        walking = placed(people.pedestrian(3, 'walk'), 1.0, -30.0, 0.0)
        lost = placed(people.pedestrian(4, 'walk'), 30.0, -30.0)
        near, far = cast.add(walking), cast.add(lost)
        assert cast.population._driven[near] and not cast.population._driven[far]
        assert clips_of(lost)['base'] == ['Idle_Loop']

    def test_a_cyclist_near_a_road_rides_it_and_the_vehicle_is_left_out_of_what_is_merged(self):
        cast = Cast(ROUTES)
        bike = placed(people.cyclist(), -10.0, -8.2, -math.pi / 2)
        row = cast.add(bike)
        assert cast.population._driven[row] and bike in cast.moving and cast.population.kind[row] == 2

    def test_a_cyclist_away_from_any_road_is_pedalled_by_whatever_moves_it(self):
        cast = Cast(ROUTES)
        bike = placed(people.cyclist(), 0.0, -30.0)
        row = cast.add(bike)
        assert not cast.population._driven[row] and row in cast.population._carried

    def test_walkers_pace_and_lane_are_their_own(self):
        cast = Cast(ROUTES)
        rows = [cast.add(placed(people.pedestrian(k, 'walk'), 0.0, -10.0 - 4.0 * k, math.pi)) for k in range(1, 5)]
        paces = {round(float(cast.population.walkers.pace[cast.population._walker_of[r]]), 4) for r in rows}
        assert len(paces) == 4 and all(1.1 <= p <= 1.45 for p in paces)


def _lowest_points(model, below=0.06):
    """The posed meshes' vertices that are at the soles of the feet at rest, as a list of (mesh, rows)."""
    found = []
    for skin, *_rest in model.mixer._skin_plans:
        for mesh in skin.meshes:
            rest = np.asarray(mesh.positions)
            rows = np.flatnonzero(rest[:, 1] < below)
            if len(rows):
                found.append((mesh, rows))
    return found


class TestTheFeetStayOnTheGround:

    @pytest.mark.parametrize('seed', [1, 3, 6])
    def test_the_foot_on_the_ground_does_not_slide_while_the_figure_walks(self, seed):
        """The soles that touch the ground move across it at under 30 per cent of the walking speed (a clip played at the wrong rate carries them at the whole of it or twice it)."""
        cast = Cast(routes_of({'path': ((0.0, -4.0), (0.0, -400.0))}))
        asset = placed(people.pedestrian(seed, 'walk'), 0.0, -10.0, 0.0)
        row = cast.add(asset)
        population = cast.population
        parts = _lowest_points(asset.model)
        assert parts
        for _ in range(120):
            population.update(1 / 60.0)
        speed = float(population.walkers.pace[population._walker_of[row]])
        angle = float(asset.rotation[1] * asset.rotation[3]) + math.pi
        cos, sin = math.cos(angle), math.sin(angle)
        heights, xs, zs = [], [], []
        for _ in range(180):
            population.update(1 / 60.0)
            posed = np.concatenate([np.asarray(mesh.posed_positions())[rows] for mesh, rows in parts])
            heights.append(posed[:, 1])
            xs.append(cos * posed[:, 0] + sin * posed[:, 2] + asset.translation[0])
            zs.append(-sin * posed[:, 0] + cos * posed[:, 2] + asset.translation[2])
        height, x, z = np.array(heights), np.array(xs), np.array(zs)
        contact = height < height.min() + 0.01
        both = contact[:-1] & contact[1:]
        assert both.sum() > 60, 'the soles are on the ground for much of a stride'
        slide = np.hypot(np.diff(x, axis=0), np.diff(z, axis=0))[both] * 60.0
        assert np.median(slide) < 0.3 * speed, 'the sole on the ground slides at %.2f m/s against a walk of %.2f' % (np.median(slide), speed)


#: What a walker needs between its line and a prop: its own half width.
BODY = 0.4


def _scene(name):
    if name == 'petrol':
        from OpenGLContext.bin.showcase.scene import Showcase
        return Showcase(0.25, traffic=False, omit=['litter', 'midrise'])
    if name == 'garden':
        from OpenGLContext.bin.showcase.garden import Garden
        return Garden(0.25, towers=0)
    from OpenGLContext.bin.showcase.bridge import Bridge
    return Bridge(0.25, traffic=False, towers=0)


@pytest.fixture(scope='module', params=['petrol', 'garden', 'bridge'])
def scene(request):
    return _scene(request.param)


class TestTheScenesRoutes:

    def test_every_figure_that_is_moved_keeps_clear_of_the_props_lamps_trees_and_piers_by_its_own_width(self, scene):
        boxes = Cast.obstacles(scene.placed + getattr(scene, 'moving', []))
        if hasattr(scene, 'plan'):
            boxes += [(x, z, 1.4, 1.4, 0.0) for z in scene.plan.bents for x in (-6.25, 6.25)]
        found = scene.cast.clearances(boxes)
        assert found, 'the scene has figures that walk'
        assert min(found) >= BODY, 'a route passes %.2f m from something' % min(found)

    def test_the_scenes_people_are_in_the_cast_and_every_walker_is_on_a_route(self, scene):
        figures = [a for a in scene.placed + getattr(scene, 'moving', []) if getattr(a, 'model', None) is not None]
        dogs = [a for a in scene.placed + getattr(scene, 'moving', []) if getattr(a, 'activity', '') == 'dog']
        assert len(scene.cast) == len(figures) + len(dogs) and len(figures) > 8
        population = scene.cast.population
        driven = np.flatnonzero(population._driven)
        assert len(driven) >= 3
        for row in driven:
            walker = population._walker_of[int(row)]
            route = population.walkers.routes[int(population.walkers.route[walker])]
            _station, off = route.nearest(population.places[int(row)])
            assert abs(off) <= 0.6

    def test_the_figures_are_each_at_a_point_of_their_clips_of_their_own_after_a_few_seconds(self, scene):
        scene.cast.settle(3.0)
        times = [round(float(track.time), 3) for track in scene.cast.population._tracks]
        assert len(set(times)) > 0.8 * len(times)


class TestTheDog:

    def test_a_dog_has_legs_and_a_tail_that_turn(self):
        dog = people.dog(1)
        assert [f'leg.{k}' in dog.named for k in range(4)] == [True] * 4 and 'tail' in dog.named
        assert dog.activity == 'dog' and dog.triangles > 1000

    def test_a_dog_near_a_walk_trots_along_it_with_its_diagonal_legs_together_and_its_tail_wagging(self):
        cast = Cast(ROUTES)
        dog = placed(people.dog(1), 1.5, -20.0, math.pi)
        cast.adopt([dog])
        assert dog in cast.moving
        z0 = dog.translation[2]
        swings = []
        for _ in range(180):
            cast.update(1 / 60.0)
            swings.append([dog.named['leg.%d' % k].rotation[3] for k in range(4)])
        swings = np.array(swings)
        assert abs(dog.translation[2] - z0) > 1.5, 'it went along the walk'
        assert swings.std() > 0.1, 'its legs swing'
        assert np.allclose(swings[:, 0], swings[:, 3]) and np.allclose(swings[:, 1], swings[:, 2]), 'the diagonal pairs go together'
        assert not np.allclose(swings[:, 0], swings[:, 1])
        assert abs(dog.named['tail'].rotation[3]) > 0.0

    def test_a_dog_travels_as_far_as_its_legs_carry_it(self):
        """A leg's swing is a cycle for each ``STRIDE`` metres of ground."""
        cast = Cast(ROUTES)
        dog = placed(people.dog(0), 0.5, -20.0, math.pi)
        cast.adopt([dog])
        for _ in range(60):
            cast.update(1 / 60.0)
        part = cast._dog_parts[0]
        start_z, start_travel = dog.translation[2], part.travel
        for _ in range(120):
            cast.update(1 / 60.0)
        assert abs(dog.translation[2] - start_z) == pytest.approx(part.travel - start_travel, abs=0.02)

    def test_a_dog_with_no_walk_in_reach_stands_with_its_legs_straight_and_its_tail_wagging(self):
        cast = Cast(ROUTES)
        dog = placed(people.dog(2), 30.0, -30.0)
        cast.adopt([dog])
        for _ in range(30):
            cast.update(1 / 60.0)
        assert all(dog.named['leg.%d' % k].rotation[3] == 0.0 for k in range(4)) and dog.named['tail'].rotation[3] != 0.0
        assert tuple(dog.translation) == (30.0, 0.0, -30.0)


class _Context:
    """The part of a context a cast reads: ``animate``, ``held`` and a view platform."""

    def __init__(self, held=None):
        from OpenGLContext.move.viewplatform import ViewPlatform
        self.held, self.callbacks, self.platform = held, [], ViewPlatform(position=(0.0, 1.5, 5.0))

    def animate(self, function):
        self.callbacks.append(function)

    def getViewPlatform(self):
        return self.platform


class TestStartingTheCast:

    def _walker(self):
        cast = Cast(ROUTES)
        asset = placed(people.pedestrian(3, 'walk'), 1.0, -30.0, math.pi)
        cast.adopt([asset])
        return cast, asset

    def test_a_cast_started_on_a_context_walks_with_the_steps_it_is_given(self):
        cast, asset = self._walker()
        context = _Context()
        cast.start(context)
        for _ in range(120):
            context.callbacks[0](1 / 60.0)
        assert asset.translation[2] != -30.0

    def test_a_cast_started_on_a_context_that_holds_its_camera_poses_once_and_stands_still(self):
        cast, asset = self._walker()
        context = _Context(held=('hero', 3.0))
        cast.start(context)
        context.callbacks[0](1 / 60.0)
        assert cast.population.posed == 1, 'the figure is posed once'
        placed_at = tuple(asset.translation)
        for _ in range(120):
            context.callbacks[0](1 / 60.0)
        assert cast.population.clock == 0.0 and tuple(asset.translation) == placed_at


class TestWhatMovesIsNotMerged:

    def test_the_assets_a_cast_moves_keep_their_shapes_when_the_scene_merges_the_rest(self, scene):
        moving = scene.cast.moving
        assert moving, 'the scene has a cyclist or a dog'
        for asset in moving:
            shapes = [c for c in _walk(asset) if type(c).__name__ == 'Shape']
            assert shapes, '%s has been merged into the ground' % asset.activity


def _walk(node):
    yield node
    for child in getattr(node, 'children', ()) or ():
        yield from _walk(child)
