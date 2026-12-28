"""A landscape as bodies in the physics world: the ground, the trunks and the rocks near a focus.

The ground is the height field the renderer draws, so a body dropped on it comes to
rest where the player would stand. The trunks stand on that ground, one cylinder
shape for each radius class. The rocks are made as a focus nears them and dropped
as it leaves.
"""
import functools
import threading

import numpy as np
import pytest

from OpenGLContext.physics.landscape import (
    Landscape, NearbyColliders, SampledGround, TrunkField, dome_proxy, ground_figures,
)
from OpenGLContext.physics.proxy import Proxy
from OpenGLContext.physics.types import Material
from OpenGLContext.physics.service import Physics
from OpenGLContext.physics.settings import PhysicsDefinition
from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.terrain import HeightField
from OpenGLContext.testing import physics as testing_physics
from OpenGLContext.testing.physics import inline_physics

run_for = functools.partial(testing_physics.run_for, frame=0.02)

LOOK = PhysicalMaterial(baseColor=(0.5, 0.5, 0.5))


def flat_field(height=5.0, extent=200.0):
    return HeightField(np.ones((8, 8)), extent, height)


def ramp_field(extent=200.0, relief=20.0):
    """Ground rising along +x, so down the slope is toward -x."""
    grid = np.linspace(0.0, 1.0, 65)[None, :] * np.ones((65, 1))
    return HeightField(grid, extent, relief)


def ball(radius=0.3, at=(0, 3, 0)):
    return surfaces.shape(surfaces.sphere(radius), LOOK, translation=at)


@pytest.fixture
def physics():
    service = inline_physics()
    yield service
    service.close()


# -- what a ground says about itself ------------------------------------------

class TestGroundFigures:
    def test_a_height_field_is_a_square_about_the_origin(self):
        extent, _, _ = ground_figures(ramp_field(extent=200.0))
        assert extent == ((-100.0, -100.0), (100.0, 100.0))

    def test_the_heights_reach_from_the_lowest_sample_to_the_highest(self):
        field = HeightField(np.array([[0.2, 0.9], [0.4, 0.5]]), 100.0, 50.0, base=10.0)
        _, (low, high), _ = ground_figures(field)
        assert low <= 10.0 + 0.2 * 50.0
        assert high >= 10.0 + 0.9 * 50.0
        assert high - low < 50.0

    def test_rock_standing_on_a_field_raises_its_ceiling(self):
        from OpenGLContext.scenegraph.rockground import RockyGround
        from OpenGLContext.scenegraph.terrain.relief import RockRelief

        field = ramp_field()
        rock = RockRelief(where=lambda x, z: np.ones(np.shape(x)), height=0.8)
        plain = ground_figures(field)[1][1]
        assert ground_figures(RockyGround(field, rock))[1][1] >= plain + 0.8

    def test_the_feature_is_one_cell_of_the_grid(self):
        _, _, feature = ground_figures(ramp_field(extent=200.0))
        assert feature == pytest.approx(200.0 / 64)

    def test_a_ground_that_is_only_a_function_is_sampled_for_its_heights(self):
        class Hill:
            def sample(self, x, z):
                return 3.0 * np.exp(-(np.asarray(x) ** 2 + np.asarray(z) ** 2) / 400.0)

        extent, (low, high), _ = ground_figures(Hill(), extent=((-50, -50), (50, 50)))
        assert extent == ((-50, -50), (50, 50))
        assert low <= 0.0 and high >= 3.0


# -- the ground and the trunks as bodies --------------------------------------

class TestALandscapeInTheWorld:
    def test_a_ball_dropped_on_the_ground_comes_to_rest_on_it(self, physics):
        field = flat_field(height=5.0)
        Landscape(physics, field)
        node = ball(0.3, at=(10.0, 9.0, -7.0))
        physics.add_dynamic(node, proxy='sphere', restitution=0.0, friction=0.9)
        run_for(physics, 3.0)
        assert node.translation[1] == pytest.approx(5.0 + 0.3, abs=0.03)

    def test_a_ball_rests_on_the_slope_it_is_dropped_on(self, physics):
        field = ramp_field()
        Landscape(physics, field)
        node = ball(0.3, at=(0.0, 14.0, 0.0))
        physics.add_dynamic(node, proxy='sphere', restitution=0.0, friction=0.9)
        run_for(physics, 4.0)
        x, y, z = node.translation
        slope = 20.0 / 200.0
        along = (y - field.height_at(x, z)) / np.sqrt(1.0 + slope * slope)
        assert along == pytest.approx(0.3, abs=0.05)

    def test_a_ball_rolling_down_the_slope_strikes_a_trunk(self, physics):
        field = ramp_field()
        trunk = np.array([[-3.0, 0.0, 0.0]])
        Landscape(physics, field, trunk, np.array([0.5]))
        node = ball(0.3, at=(0.0, field.height_at(0.0, 0.0) + 0.3, 0.0))
        physics.add_dynamic(node, proxy='sphere', restitution=0.0, friction=0.2)
        run_for(physics, 6.0)
        x = node.translation[0]
        assert x == pytest.approx(-3.0 + 0.5 + 0.3, abs=0.1)

    def test_a_ball_rolling_down_the_slope_goes_on_where_there_is_no_trunk(self, physics):
        field = ramp_field()
        Landscape(physics, field, np.array([[-3.0, 0.0, 6.0]]), np.array([0.5]))
        node = ball(0.3, at=(0.0, field.height_at(0.0, 0.0) + 0.3, 0.0))
        physics.add_dynamic(node, proxy='sphere', restitution=0.0, friction=0.2)
        run_for(physics, 6.0)
        assert node.translation[0] < -4.0

    def test_a_trunk_stands_on_the_ground_whatever_height_its_position_names(self, physics):
        field = flat_field(height=5.0)
        landscape = Landscape(physics, field, np.array([[4.0, -100.0, 4.0]]), np.array([0.4]),
                              trunk_height=10.0, trunk_sink=1.0)
        top = physics.raycast((4.0, 50.0, 4.0), (0.0, -1.0, 0.0))
        assert top.point[1] == pytest.approx(5.0 - 1.0 + 10.0, abs=0.02)
        assert landscape.trunk_count == 1

    def test_trunks_of_alike_radius_share_a_shape(self, physics):
        radii = np.array([0.31, 0.33, 0.34, 0.52])
        positions = np.array([[x * 5.0, 0.0, 0.0] for x in range(4)])
        landscape = Landscape(physics, flat_field(), positions, radii)
        assert len(landscape.trunks) == 2
        assert landscape.trunk_count == 4

    def test_a_trunk_is_never_thinner_than_its_radius(self, physics):
        Landscape(physics, flat_field(), np.array([[0.0, 0.0, 0.0]]), np.array([0.41]))
        assert physics.raycast((-5.0, 6.0, 0.0), (1.0, 0.0, 0.0)).point[0] \
            <= -0.41 + 1e-6

    def test_trunks_with_no_radius_are_posts(self, physics):
        landscape = Landscape(physics, flat_field(), np.array([[0.0, 0.0, 0.0]]))
        assert landscape.trunk_count == 1

    def test_removing_the_landscape_takes_the_ground_and_the_trunks_out(self, physics):
        landscape = Landscape(physics, flat_field(), np.array([[4.0, 0.0, 4.0]]),
                              np.array([0.4]))
        landscape.remove()
        landscape.remove()
        physics.frame(0.02)
        assert physics.raycast((4.0, 50.0, 4.0), (0.0, -1.0, 0.0)) is None

    def test_a_landscape_that_follows_a_focus_makes_the_tiles_ahead_of_it(self, physics):
        ground = CountingGround()
        landscape = Landscape(physics, ground)
        focus = [10.0, 0.0, 10.0]
        landscape.follow(lambda: tuple(focus))
        physics.frame(0.02)
        assert landscape.surface.wait(10.0)
        assert landscape.surface.tile_count == 9
        focus[0] = 100.0
        physics.frame(0.02)
        assert landscape.surface.wait(10.0)
        assert landscape.surface.tile_count > 9
        landscape.remove()

    def test_a_landscape_that_follows_a_focus_asks_again_only_in_another_tile(self, physics):
        ground = CountingGround()
        landscape = Landscape(physics, ground)
        focus = [10.0, 0.0, 10.0]
        landscape.follow(lambda: tuple(focus))
        physics.frame(0.02)
        landscape.surface.wait(10.0)
        calls = ground.calls
        focus[0] = 12.0
        physics.frame(0.02)
        landscape.surface.wait(10.0)
        assert ground.calls == calls
        landscape.remove()

    def test_a_landscape_with_nothing_to_stand_on_it_is_only_the_ground(self, physics):
        landscape = Landscape(physics, flat_field())
        assert landscape.trunk_count == 0 and landscape.trunks == []


# -- trunks made as a focus nears them ----------------------------------------

def avenue(count=21, spacing=10.0):
    """Trunks in a line along x, centred on the origin."""
    xs = (np.arange(count) - count // 2) * spacing
    return np.stack((xs, np.zeros(count), np.zeros(count)), axis=1)


def trunk_top_at(physics, x, z=0.0):
    """The height of the first thing a ray dropped at ``(x, z)`` meets."""
    return physics.raycast((x, 80.0, z), (0.0, -1.0, 0.0)).point[1]


class TestTrunkField:
    def test_it_answers_the_trunks_within_reach_of_a_point(self):
        field = TrunkField(avenue(), np.full(21, 0.4), flat_field())
        positions, radii = field.near(0.0, 0.0, 25.0)
        assert sorted(positions[:, 0]) == [-20.0, -10.0, 0.0, 10.0, 20.0]
        assert radii.tolist() == [0.4] * 5

    def test_it_answers_each_trunk_on_the_ground_under_it(self):
        field = TrunkField(np.array([[40.0, -100.0, 0.0]]), np.array([0.4]), ramp_field())
        positions, _ = field.near(40.0, 0.0, 5.0)
        assert positions[0, 1] == pytest.approx(ramp_field().height_at(40.0, 0.0))

    def test_a_point_off_the_edge_of_the_trunks_has_none_near(self):
        field = TrunkField(avenue(), np.full(21, 0.4), flat_field())
        positions, radii = field.near(5000.0, -5000.0, 50.0)
        assert positions.shape == (0, 3) and radii.shape == (0,)

    def test_it_agrees_with_reading_every_trunk(self):
        rng = np.random.default_rng(7)
        spots = rng.uniform(-400.0, 400.0, (3000, 3))
        radii = rng.uniform(0.2, 0.8, 3000)
        field = TrunkField(spots, radii, flat_field(extent=1000.0), cell=30.0)
        for x, z in ((0.0, 0.0), (-390.0, 395.0), (123.0, -77.0)):
            positions, found = field.near(x, z, 60.0)
            inside = (np.abs(spots[:, 0] - x) <= 60.0) & (np.abs(spots[:, 2] - z) <= 60.0)
            assert sorted(positions[:, 0]) == pytest.approx(sorted(spots[inside, 0]))
            assert sorted(found) == pytest.approx(sorted(radii[inside]))

    def test_it_counts_its_trunks(self):
        assert len(TrunkField(avenue(), np.full(21, 0.4), flat_field())) == 21


class TestStreamedTrunks:
    def test_only_the_trunks_near_the_focus_stand(self, physics):
        landscape = Landscape(physics, flat_field(), avenue(), np.full(21, 0.4), trunk_reach=25.0)
        landscape.follow(lambda: (0.0, 0.0, 0.0))
        physics.frame(0.02)
        assert landscape.trunk_count == 21
        assert landscape.trunks_standing == 5
        assert trunk_top_at(physics, 20.0) > 20.0
        assert trunk_top_at(physics, 50.0) == pytest.approx(5.0, abs=0.02)

    def test_trunks_are_made_and_dropped_as_the_focus_moves(self, physics):
        landscape = Landscape(physics, flat_field(), avenue(), np.full(21, 0.4), trunk_reach=25.0)
        focus = [0.0, 0.0, 0.0]
        landscape.follow(lambda: tuple(focus))
        physics.frame(0.02)
        focus[0] = 100.0
        physics.frame(0.02)
        physics.frame(0.02)
        assert trunk_top_at(physics, 100.0) > 20.0
        assert trunk_top_at(physics, 0.0) == pytest.approx(5.0, abs=0.02)
        assert landscape.trunks_standing == 3

    def test_a_forest_larger_than_the_world_holds_stands_a_neighbourhood_at_a_time(self):
        service = Physics(PhysicsDefinition(mode='inline', tickHz=100.0, maxBodies=400))
        try:
            xs, zs = np.meshgrid(np.arange(-100.0, 100.0, 4.0), np.arange(-100.0, 100.0, 4.0))
            spots = np.stack((xs.ravel(), np.zeros(xs.size), zs.ravel()), axis=1)
            assert len(spots) == 2500
            landscape = Landscape(service, flat_field(), spots, np.full(len(spots), 0.3),
                                  trunk_reach=12.0)
            landscape.follow(lambda: (0.0, 0.0, 0.0))
            service.frame(0.02)
            assert 0 < landscape.trunks_standing < 100
        finally:
            service.close()

    def test_all_the_trunks_at_once_are_refused_past_the_worlds_limit(self):
        service = Physics(PhysicsDefinition(mode='inline', maxBodies=10))
        try:
            with pytest.raises(ValueError, match='maxBodies'):
                Landscape(service, flat_field(), avenue(), np.full(21, 0.4))
        finally:
            service.close()

    def test_a_streamed_trunk_stands_on_the_ground_whatever_height_its_position_names(self, physics):
        field = ramp_field()
        landscape = Landscape(physics, field, np.array([[40.0, -100.0, 0.0]]), np.array([0.4]),
                              trunk_height=10.0, trunk_sink=1.0, trunk_reach=20.0)
        landscape.follow(lambda: (40.0, 0.0, 0.0))
        physics.frame(0.02)
        assert trunk_top_at(physics, 40.0) == pytest.approx(
            field.height_at(40.0, 0.0) - 1.0 + 10.0, abs=0.02)

    def test_none_stand_until_the_landscape_follows_a_focus(self, physics):
        landscape = Landscape(physics, flat_field(), avenue(), np.full(21, 0.4), trunk_reach=25.0)
        physics.frame(0.02)
        assert landscape.trunk_count == 21 and landscape.trunks_standing == 0

    def test_a_trunk_reach_is_a_positive_distance(self, physics):
        for reach in (0.0, -5.0):
            with pytest.raises(ValueError, match='trunk_reach'):
                Landscape(physics, flat_field(), avenue(), trunk_reach=reach)

    def test_streamed_trunks_carry_the_material_the_landscape_was_given(self, physics):
        landscape = Landscape(physics, flat_field(), avenue(3), np.full(3, 0.4), trunk_reach=25.0,
                              friction=0.9, restitution=0.1)
        (handle,) = landscape.follow(lambda: (0.0, 0.0, 0.0))
        physics.frame(0.02)
        bodies = list(handle.bodies.values())
        assert len(bodies) == 3
        assert all(body.friction == pytest.approx(0.9) for body in bodies)
        assert all(body.restitution == pytest.approx(0.1) for body in bodies)

    def test_removing_the_landscape_takes_the_streamed_trunks_out(self, physics):
        landscape = Landscape(physics, flat_field(), avenue(), np.full(21, 0.4), trunk_reach=25.0)
        landscape.follow(lambda: (0.0, 0.0, 0.0))
        physics.frame(0.02)
        landscape.remove()
        landscape.remove()
        physics.frame(0.02)
        assert landscape.trunks_standing == 0
        assert physics.raycast((0.0, 80.0, 0.0), (0.0, -1.0, 0.0)) is None

    def test_following_answers_what_it_set_going(self, physics):
        bare = Landscape(physics, flat_field())
        assert bare.follow(lambda: (0.0, 0.0, 0.0)) == ()
        streamed = Landscape(physics, flat_field(), avenue(), trunk_reach=25.0)
        assert len(streamed.follow(lambda: (0.0, 0.0, 0.0))) == 1


# -- the ground, answered from tiles of its own samples ------------------------

class CountingGround:
    """A ground that counts the calls made of it and the points they asked about."""

    def __init__(self):
        self.calls = 0
        self.points = 0

    def sample(self, x, z):
        self.calls += 1
        self.points += np.size(x)
        x, z = np.asarray(x, dtype='d'), np.asarray(z, dtype='d')
        return 2.0 * np.sin(x / 10.0) + np.cos(z / 7.0)


class TestSampledGround:
    def test_it_answers_what_the_ground_answers(self):
        ground = CountingGround()
        cached = SampledGround(ground, spacing=0.5)
        rng = np.random.default_rng(2)
        x, z = rng.uniform(-200, 200, 500), rng.uniform(-200, 200, 500)
        assert cached.sample(x, z) == pytest.approx(ground.sample(x, z), abs=2e-3)

    def test_the_ground_of_a_landscape_is_given_the_normals_of_the_tiles(self, physics):
        landscape = Landscape(physics, CountingGround())
        assert landscape.body.proxy.params['normal'] == landscape.surface.normal

    def test_a_tile_is_sampled_once_whatever_it_is_asked(self):
        ground = CountingGround()
        cached = SampledGround(ground, spacing=0.5, tile=32.0)
        rng = np.random.default_rng(3)
        for _ in range(50):
            cached.sample(rng.uniform(1.0, 30.0, 49), rng.uniform(1.0, 30.0, 49))
        assert ground.calls == 1

    def test_a_scalar_and_an_array_of_any_shape_are_answered_in_kind(self):
        cached = SampledGround(CountingGround(), spacing=0.5)
        assert np.shape(cached.sample(3.0, 4.0)) == ()
        assert cached.sample(np.zeros((3, 4)), np.zeros((3, 4))).shape == (3, 4)

    def test_points_across_tile_edges_agree_with_the_ground(self):
        ground = CountingGround()
        cached = SampledGround(ground, spacing=0.5, tile=32.0)
        x = np.array([31.99, 32.0, 32.01, 63.99, 64.0, -0.01, 0.0])
        assert cached.sample(x, x[::-1]) == pytest.approx(ground.sample(x, x[::-1]), abs=2e-3)

    def test_its_normals_are_those_of_the_ground(self):
        class Plane:
            def sample(self, x, z):
                return 0.3 * np.asarray(x, dtype='d') - 0.1 * np.asarray(z, dtype='d')

        cached = SampledGround(Plane(), spacing=0.5)
        x, z = np.array([3.0, 40.0, -70.0]), np.array([1.0, -20.0, 33.0])
        normals = cached.normal(x, z)
        expected = np.array([-0.3, 1.0, 0.1]) / np.linalg.norm([-0.3, 1.0, 0.1])
        assert normals.shape == (3, 3)
        for normal in normals:
            assert normal == pytest.approx(expected, abs=1e-6)

    def test_its_normals_across_tiles_are_unit_vectors_of_the_slope(self):
        cached = SampledGround(CountingGround(), spacing=0.5, tile=32.0)
        rng = np.random.default_rng(5)
        x, z = rng.uniform(-100, 100, (2, 200))
        normals = cached.normal(x, z)
        assert np.linalg.norm(normals, axis=-1) == pytest.approx(1.0)
        slope_x = (cached.sample(x + 0.1, z) - cached.sample(x - 0.1, z)) / 0.2
        assert (-normals[:, 0] / normals[:, 1]) == pytest.approx(slope_x, abs=0.05)

    def test_a_height_and_the_normal_at_the_same_points_are_read_once(self):
        cached = SampledGround(CountingGround(), spacing=0.5)
        x, z = np.array([3.0, 4.0, 5.0]), np.array([1.0, 2.0, 3.0])
        reads = []
        original = cached._read  # noqa: SLF001 counting the reads the cache makes
        cached._read = lambda *a: reads.append(a) or original(*a)  # noqa: SLF001 the reads the cache makes are what is counted
        height = cached.sample(x, z)
        normal = cached.normal(x, z)
        assert len(reads) == 1
        assert height.shape == (3,) and normal.shape == (3, 3)

    def test_changed_points_are_read_again(self):
        cached = SampledGround(CountingGround(), spacing=0.5)
        x, z = np.array([3.0, 4.0]), np.array([1.0, 2.0])
        first = cached.sample(x, z)
        x[0] = 30.0
        assert cached.sample(x, z)[0] != first[0]

    def test_the_tiles_around_a_point_are_made_ahead_of_the_asking(self):
        ground = CountingGround()
        cached = SampledGround(ground, spacing=0.5, tile=32.0)
        cached.prefetch(10.0, 10.0)
        assert cached.wait(10.0)
        assert cached.tile_count == 9
        calls = ground.calls
        cached.sample(np.array([-20.0, 40.0]), np.array([45.0, -30.0]))
        assert ground.calls == calls
        cached.close()

    def test_making_tiles_ahead_does_not_hold_up_the_caller(self):
        release = threading.Event()
        stuck = []

        class Held(CountingGround):
            def sample(self, x, z):
                if not release.wait(30.0):
                    stuck.append(True)
                return super().sample(x, z)

        cached = SampledGround(Held(), spacing=1.0, tile=16.0)
        cached.prefetch(0.0, 0.0)
        assert not stuck and cached.tile_count == 0
        release.set()
        assert cached.wait(10.0)
        cached.close()

    def test_a_tile_asked_for_while_it_is_made_ahead_is_not_made_twice_by_the_asking(self):
        ground = CountingGround()
        cached = SampledGround(ground, spacing=0.5, tile=32.0)
        cached.prefetch(10.0, 10.0)
        cached.wait(10.0)
        cached.prefetch(10.0, 10.0)
        cached.wait(10.0)
        assert ground.calls == 9
        cached.close()

    def test_tiles_asked_for_ahead_are_made_nearest_first(self):
        order = []

        class Ordered(CountingGround):
            def sample(self, x, z):
                order.append((round(float(x[0, 0]) / 32.0), round(float(z[0, 0]) / 32.0)))
                return super().sample(x, z)

        cached = SampledGround(Ordered(), spacing=1.0, tile=32.0)
        cached.prefetch(10.0, 10.0)
        cached.wait(10.0)
        assert order[0] == (0, 0)
        cached.close()

    def test_the_tiles_it_keeps_are_bounded(self):
        cached = SampledGround(CountingGround(), spacing=1.0, tile=16.0, kept=4)
        for k in range(20):
            cached.sample(np.array([k * 16.0 + 1.0]), np.array([1.0]))
        assert cached.tile_count <= 4

    def test_threads_asking_together_get_the_same_answers(self):
        ground = CountingGround()
        cached = SampledGround(ground, spacing=0.5, tile=32.0, kept=8)
        rng = np.random.default_rng(4)
        x, z = rng.uniform(-100, 100, 4000), rng.uniform(-100, 100, 4000)
        expected = ground.sample(x, z)
        failures = []

        def ask(offset):
            for start in range(offset, 4000, 400):
                piece = slice(start, start + 100)
                got = cached.sample(x[piece], z[piece])
                if not np.allclose(got, expected[piece], atol=2e-3):
                    failures.append(start)

        threads = [threading.Thread(target=ask, args=(k * 100,)) for k in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert failures == []


# -- rocks near a focus ----------------------------------------------------------

class Rocks:
    """What a rock field answers: domes about points, as ``mounds_near`` does."""

    def __init__(self, domes):
        self.domes = domes
        self.asked = []

    def __call__(self, x, z, reach):
        self.asked.append((x, z, reach))
        keep = [d for d in self.domes if abs(d[0] - x) <= reach and abs(d[2] - z) <= reach]
        if not keep:
            return (np.zeros((0, 3), 'f'), np.zeros(0, 'f'), np.zeros(0, 'f'), np.zeros(0, 'f'))
        positions = np.array([d[:3] for d in keep], 'f')
        return (positions, np.array([d[3] for d in keep], 'f'),
                np.array([d[4] for d in keep], 'f'), np.array([d[5] for d in keep], 'f'))


def dome(x, z, radius=1.0, rim=0.1, top=0.5, y=0.0):
    return (x, y, z, radius, rim, top)


class TestDomeShape:
    def test_it_rises_from_the_rim_to_the_top(self, physics):
        physics.add_static(None, proxy=dome_proxy(1.0, 0.1, 0.5))
        top = physics.raycast((0.0, 5.0, 0.0), (0.0, -1.0, 0.0))
        assert top.point[1] == pytest.approx(0.5, abs=0.02)
        edge = physics.raycast((0.9, 5.0, 0.0), (0.0, -1.0, 0.0))
        assert 0.1 <= edge.point[1] <= 0.5

    def test_it_is_as_wide_as_its_radius(self, physics):
        physics.add_static(None, proxy=dome_proxy(1.0, 0.1, 0.5))
        assert physics.raycast((3.0, 0.05, 0.0), (-1.0, 0.0, 0.0)).point[0] \
            == pytest.approx(1.0, abs=0.02)

    def test_alike_measurements_make_the_same_proxy(self):
        assert dome_proxy(1.001, 0.1, 0.5) is dome_proxy(1.004, 0.1, 0.5)
        assert dome_proxy(1.0, 0.1, 0.5) is not dome_proxy(1.2, 0.1, 0.5)

    def test_it_is_a_proxy(self):
        assert isinstance(dome_proxy(1.0, 0.1, 0.5), Proxy)


class TestColliderSourceOptions:
    def test_a_source_added_with_a_material_makes_its_bodies_of_it(self, physics):
        rocks = Rocks([dome(2.0, 0.0)])
        handle = physics.add_collider_source(NearbyColliders(rocks, reach=20.0),
                                             focus=lambda: (0, 0, 0), friction=0.8, restitution=0.2)
        physics.frame(0.02)
        (body,) = handle.bodies.values()
        assert body.friction == pytest.approx(0.8)
        assert body.restitution == pytest.approx(0.2)

    def test_a_source_added_with_no_options_makes_its_bodies_of_the_default_material(self, physics):
        rocks = Rocks([dome(2.0, 0.0)])
        handle = physics.add_collider_source(NearbyColliders(rocks, reach=20.0),
                                             focus=lambda: (0, 0, 0))
        physics.frame(0.02)
        (body,) = handle.bodies.values()
        assert body.friction == pytest.approx(Material().staticFriction)


class TestNearbyColliders:
    def test_rocks_within_reach_get_bodies(self, physics):
        rocks = Rocks([dome(2.0, 0.0), dome(60.0, 0.0)])
        physics.add_collider_source(NearbyColliders(rocks, reach=20.0), focus=lambda: (0, 0, 0))
        physics.frame(0.02)
        assert physics.raycast((2.0, 5.0, 0.0), (0, -1, 0)).point[1] == pytest.approx(0.5, abs=0.02)
        assert physics.raycast((60.0, 5.0, 0.0), (0, -1, 0)) is None

    def test_rocks_are_made_as_the_focus_nears_them_and_dropped_as_it_leaves(self, physics):
        rocks = Rocks([dome(60.0, 0.0)])
        focus = [0.0, 0.0, 0.0]
        physics.add_collider_source(NearbyColliders(rocks, reach=20.0, refresh=1.0),
                                    focus=lambda: tuple(focus))
        physics.frame(0.02)
        assert physics.raycast((60.0, 5.0, 0.0), (0, -1, 0)) is None
        focus[0] = 50.0
        physics.frame(0.02)
        assert physics.raycast((60.0, 5.0, 0.0), (0, -1, 0)) is not None
        focus[0] = -100.0
        physics.frame(0.02)
        physics.frame(0.02)
        assert physics.raycast((60.0, 5.0, 0.0), (0, -1, 0)) is None

    def test_a_rock_just_past_reach_is_kept_once_it_has_been_made(self):
        rocks = Rocks([dome(21.0, 0.0)])
        source = NearbyColliders(rocks, reach=20.0, refresh=0.5)
        assert source.update((0.0, 0.0, 0.0)).add == []
        assert len(source.update((5.0, 0.0, 0.0)).add) == 1
        changes = source.update((-0.5, 0.0, 0.0))
        assert changes.add == [] and changes.remove == []

    def test_a_focus_that_has_hardly_moved_asks_the_field_nothing(self):
        rocks = Rocks([dome(2.0, 0.0)])
        source = NearbyColliders(rocks, reach=20.0, refresh=2.0)
        source.update((0.0, 0.0, 0.0))
        source.update((0.5, 0.0, 0.5))
        source.update((1.0, 0.0, 0.0))
        assert len(rocks.asked) == 1
        source.update((3.0, 0.0, 0.0))
        assert len(rocks.asked) == 2

    def test_a_rock_is_added_once_and_removed_once(self):
        rocks = Rocks([dome(2.0, 0.0)])
        source = NearbyColliders(rocks, reach=20.0, refresh=0.0)
        first = source.update((0.0, 0.0, 0.0))
        again = source.update((0.1, 0.0, 0.0))
        assert len(first.add) == 1 and again.add == []
        gone = source.update((500.0, 0.0, 0.0))
        assert len(gone.remove) == 1 and gone.add == []
        assert gone.remove[0] == first.add[0][0]

    def test_rocks_of_alike_size_share_a_shape(self):
        rocks = Rocks([dome(2.0, 0.0), dome(5.0, 5.0)])
        added = NearbyColliders(rocks, reach=20.0).update((0.0, 0.0, 0.0)).add
        assert added[0][1] is added[1][1]

    def test_a_field_that_answers_columns_only_makes_cylinders_pushed_out_of_at_any_height(
            self, physics):
        def posts(x, z, reach):
            return np.array([[3.0, 0.0, 0.0]], 'f'), np.array([0.4], 'f')

        physics.add_collider_source(NearbyColliders(posts, reach=20.0, height=6.0, sink=0.5),
                                    focus=lambda: (0, 0, 0))
        physics.frame(0.02)
        assert physics.raycast((3.0, 20.0, 0.0), (0, -1, 0)).point[1] == pytest.approx(5.5, abs=0.02)
        assert physics.raycast((0.0, 3.0, 0.0), (1, 0, 0)).point[0] == pytest.approx(2.6, abs=0.02)

    def test_a_walker_climbs_the_dome_it_can_step_onto(self, physics):
        Landscape(physics, flat_field(height=0.0))
        rocks = Rocks([dome(0.0, -6.0, radius=1.5, rim=0.1, top=0.4)])
        me = physics.add_character(position=(0.0, 0.0, 0.0))
        physics.add_collider_source(NearbyColliders(rocks, reach=20.0),
                                    focus=lambda: me.position)
        me.set_move((0, 0, -1))
        highest = 0.0
        for _ in range(60 * 5):
            physics.frame(1 / 60)
            highest = max(highest, me.position[1])
        assert highest > 0.35
        assert me.position[2] < -8.0

    def test_a_walker_is_stopped_by_a_dome_too_tall_to_step_onto(self, physics):
        Landscape(physics, flat_field(height=0.0))
        rocks = Rocks([dome(0.0, -6.0, radius=1.5, rim=0.9, top=1.4)])
        me = physics.add_character(position=(0.0, 0.0, 0.0))
        physics.add_collider_source(NearbyColliders(rocks, reach=20.0), focus=lambda: me.position)
        me.set_move((0, 0, -1))
        for _ in range(60 * 6):
            physics.frame(1 / 60)
        assert np.hypot(me.position[0], me.position[2] + 6.0) >= 1.5 + me.capabilities.radius - 0.05
        assert me.position[1] == pytest.approx(0.0, abs=0.05)


def rippled_field():
    """Cells 1.25 m across over ripples whose twist a collision grid of another size misses."""
    xs = np.linspace(-80.0, 80.0, 129)
    grid = 0.5 * np.sin((xs[None, :] + xs[:, None]) / 4.0) + 1.2 * np.sin(xs[None, :] / 9.0) * np.cos(xs[:, None] / 11.0)
    return HeightField(grid, 160.0, 1.0)


def test_the_ground_a_body_meets_is_the_surface_the_height_field_draws_to_5mm():
    field = rippled_field()
    physics = Physics(PhysicsDefinition(mode='inline', tickHz=120.0))
    try:
        physics.add_ground(field)
        for _ in range(5):
            physics.frame(1 / 60)
        points = np.random.default_rng(1).uniform(-30.0, 30.0, (200, 2))
        found = np.array([physics.raycast((x, 20.0, z), (0.0, -1.0, 0.0), 40.0).point[1]
                          for x, z in points])
        assert found == pytest.approx(field.sample(points[:, 0], points[:, 1]), abs=0.005)
    finally:
        physics.close()


def test_a_feature_size_given_to_add_ground_is_the_one_used():
    physics = Physics(PhysicsDefinition(mode='inline', tickHz=120.0))
    try:
        assert physics.add_ground(rippled_field(), feature=2.0).proxy.params['feature'] == 2.0
        assert physics.add_ground(rippled_field()).proxy.params['feature'] == pytest.approx(0.5)
    finally:
        physics.close()
