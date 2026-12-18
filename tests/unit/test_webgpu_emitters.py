"""Emissive shapes as lights: which shapes glow, where their lights are and how bright, with no device."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpuemitters as emitters
from OpenGLContext.passes import webgpulights as lights

IDENTITY = np.eye(4)[None]
GLOW = np.array([[4.0, 2.0, 1.0]])


def place(x=0.0, y=0.0, z=0.0, scale=(1.0, 1.0, 1.0)):
    world = np.eye(4)
    world[0, 0], world[1, 1], world[2, 2] = scale
    world[3, :3] = (x, y, z)
    return world


def found(extents=(1.0, 1.0, 1.0), world=None, colour=GLOW, centre=(0.0, 0.0, 0.0), threshold=1.0):
    worlds = IDENTITY if world is None else world[None]
    return emitters.emitters_of(worlds, np.array([centre]), np.array([extents]) / 2.0, colour, threshold)


class TestWhichShapesGlow:
    def test_a_shape_below_the_threshold_lights_nothing(self):
        assert found(colour=np.array([[0.5, 0.2, 0.1]]), threshold=1.0) is None

    def test_a_shape_with_a_channel_at_the_threshold_lights(self):
        assert len(found(colour=np.array([[1.0, 0.0, 0.0]]), threshold=1.0)) == 1

    def test_the_brightest_channel_decides(self):
        assert found(colour=np.array([[0.0, 0.0, 5.0]])) is not None

    def test_only_the_glowing_shapes_among_many_are_lit(self):
        worlds = np.stack([place(0), place(1), place(2)])
        colours = np.array([[0.0, 0.0, 0.0], [3.0, 3.0, 3.0], [0.2, 0.2, 0.2]])
        made = emitters.emitters_of(worlds, np.zeros((3, 3)), np.full((3, 3), 0.5), colours)
        assert len(made) == 1
        assert made.position[0].tolist() == pytest.approx([1.0, 0.0, 0.0])

    def test_no_shapes_light_nothing(self):
        assert emitters.emitters_of(np.zeros((0, 4, 4)), np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3))) is None

    def test_a_threshold_of_zero_or_less_lights_nothing(self):
        assert found(threshold=0.0) is None

    def test_a_colour_that_is_not_finite_lights_nothing(self):
        assert found(colour=np.array([[np.inf, 1.0, 1.0]])) is None


class TestWhereAndHowBright:
    def test_a_cube_is_one_light_at_its_centre(self):
        made = found(world=place(2.0, 3.0, -4.0), centre=(0.0, 0.5, 0.0))
        assert len(made) == 1
        assert made.position[0].tolist() == pytest.approx([2.0, 3.5, -4.0])

    def test_a_cubes_light_shows_a_quarter_of_its_surface(self):
        made = found(extents=(2.0, 2.0, 2.0))
        assert made.intensity[0] == pytest.approx(6 * 4 / 4)

    def test_the_light_has_the_shapes_emissive_colour(self):
        assert found().colour[0].tolist() == pytest.approx(GLOW[0].tolist())

    def test_the_place_scales_the_extents(self):
        scaled = found(extents=(1.0, 1.0, 1.0), world=place(scale=(2.0, 2.0, 2.0)))
        assert scaled.intensity[0] == pytest.approx(6 * 4 / 4)

    def test_a_long_strip_is_split_along_its_length(self):
        made = found(extents=(4.0, 0.05, 0.05))
        assert len(made) == emitters.MAX_PARTS
        assert made.position[:, 0].min() == pytest.approx(-2.0 + 4.0 / emitters.MAX_PARTS / 2)
        assert made.position[:, 0].max() == pytest.approx(2.0 - 4.0 / emitters.MAX_PARTS / 2)
        assert np.allclose(made.position[:, 1:], 0.0)

    def test_the_parts_share_the_shapes_light_equally(self):
        whole = found(extents=(4.0, 0.05, 0.05))
        assert whole.intensity.sum() == pytest.approx(2 * (4 * 0.05 * 2 + 0.05 * 0.05) / 4)

    def test_a_strip_turned_about_y_is_split_along_the_turned_length(self):
        world = np.eye(4)
        world[0, :3] = (0.0, 0.0, -1.0)
        world[2, :3] = (1.0, 0.0, 0.0)
        made = found(extents=(4.0, 0.05, 0.05), world=world)
        assert np.allclose(made.position[:, 0], 0.0) and made.position[:, 2].max() > 1.0

    def test_a_square_sign_is_one_light(self):
        assert len(found(extents=(1.0, 1.0, 0.1))) == 1

    def test_a_sign_twice_as_wide_as_it_is_high_is_two_lights_across_its_width(self):
        made = found(extents=(2.0, 1.0, 0.1))
        assert made.position[:, 0].tolist() == pytest.approx([-0.5, 0.5])

    def test_the_source_is_half_the_larger_of_a_part_and_the_cross_section(self):
        assert found(extents=(1.0, 3.0, 0.1)).source[0] == pytest.approx(0.5)
        assert found(extents=(0.5, 0.5, 0.5)).source[0] == pytest.approx(0.25)
        strip = found(extents=(4.0, 0.05, 0.05))
        assert strip.source[0] == pytest.approx(0.5 * 4.0 / emitters.MAX_PARTS)


class TestRows:
    def test_the_rows_are_point_lights_in_eye_space_marked_as_sampled(self):
        made = found(world=place(1.0, 0.0, -5.0))
        view = np.eye(4)
        view[3, :3] = (0.0, 0.0, -2.0)
        rows = made.rows(view)
        assert rows.shape == (1, lights.ROW_FLOATS)
        assert rows[0, lights.KIND] == 2
        assert rows[0, lights.POSITION].tolist() == pytest.approx([1.0, 0.0, -7.0])
        near = made.near[0]
        assert rows[0, lights.ATTENUATION].tolist() == pytest.approx([near * near, -2.0 * near, 1.0], abs=1e-6) or near == 0.0
        assert rows[0, 22] == 1.0
        assert rows[0, 23] == pytest.approx(made.source[0])

    def test_a_light_reaches_as_far_as_it_leaves_the_cutoff_of_radiance(self):
        made = found()
        rows = made.rows(np.eye(4))
        peak = float(rows[0, lights.COLOUR].max() * rows[0, lights.INTENSITY])
        near = float(made.near[0])
        reach = near + (peak / emitters.CUTOFF) ** 0.5
        assert rows[0, lights.RANGE] == pytest.approx(emitters.RANGE_RATIO * reach, rel=1e-5)
        assert lights.reaches(rows)[0] == pytest.approx(rows[0, lights.RANGE], rel=1e-5), 'the tile lists use it'
        assert peak / (reach - near) ** 2 == pytest.approx(emitters.CUTOFF, rel=1e-5)

    def test_a_dimmer_light_reaches_less_far(self):
        bright = found(colour=np.array([[8.0, 0.0, 0.0]])).rows(np.eye(4))
        dim = found(colour=np.array([[4.0, 0.0, 0.0]])).rows(np.eye(4))
        assert dim[0, lights.RANGE] < bright[0, lights.RANGE]

    def test_a_point_is_lit_from_its_distance_less_the_nearness_of_the_shape(self):
        made = found(extents=(0.4, 1.0, 0.4))
        assert made.near[0] == pytest.approx(emitters.NEAR * 0.4)
        a, b, c = found(extents=(0.4, 1.0, 0.4)).rows(np.eye(4))[0, lights.ATTENUATION]
        for distance in (1.0, 2.5):
            assert 1.0 / (a + b * distance + c * distance * distance) == pytest.approx(1.0 / (distance - made.near[0]) ** 2)

    def test_the_rows_of_a_frame_without_traced_shadows_are_not_sampled(self):
        assert found().rows(np.eye(4), sampled=False)[0, 22] == 0.0

    def test_a_point_nearer_a_light_than_its_part_is_long_is_lit_as_if_it_were_that_far(self):
        row = found().rows(np.eye(4))
        assert row[0, lights.FLOOR] == pytest.approx(1.0)

    def test_the_rows_of_no_lights_are_empty(self):
        made = emitters.Emitters(np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0), np.zeros(0))
        assert made.rows(np.eye(4)).shape == (0, lights.ROW_FLOATS)

    def test_a_thousand_shapes_are_made_into_rows_in_a_frames_time(self):
        import time
        rng = np.random.default_rng(2)
        worlds = np.tile(np.eye(4), (1000, 1, 1))
        worlds[:, 3, :3] = rng.uniform(-50, 50, (1000, 3))
        started = time.perf_counter()
        made = emitters.emitters_of(worlds, np.zeros((1000, 3)), np.full((1000, 3), 0.5), np.full((1000, 3), 3.0))
        made.rows(np.eye(4))
        assert time.perf_counter() - started < 0.05


def scattered_shapes(seed, count):
    """``count`` shapes turned, scaled, mirrored and placed at random, about a third of them dim, some cubes and some strips."""
    rng = np.random.default_rng(seed)
    worlds = np.tile(np.eye(4), (count, 1, 1))
    turned, _ = np.linalg.qr(rng.normal(size=(count, 3, 3)))
    worlds[:, :3, :3] = turned * rng.uniform(0.1, 4.0, (count, 3, 1))
    worlds[:, 3, :3] = rng.uniform(-50.0, 50.0, (count, 3))
    halves = rng.uniform(0.0, 1.0, (count, 3)) * rng.choice([0.05, 1.0, 20.0], (count, 3))
    halves[::7] = 0.5
    colours = rng.uniform(0.0, 4.0, (count, 3)).astype(np.float32)
    colours[::3] *= 0.1
    return worlds, rng.uniform(-1.0, 1.0, (count, 3)), halves, colours


class TestNativeEmitters:
    @pytest.mark.parametrize('seed, count', [(1, 1), (2, 9), (3, 300)])
    def test_the_native_lights_are_the_numpy_lights(self, monkeypatch, seed, count):
        native = pytest.importorskip('opengl_render_core')
        shapes = scattered_shapes(seed, count)
        monkeypatch.setattr(emitters, 'NATIVE', None)
        expected = emitters.emitters_of(*shapes, threshold=1.0)
        monkeypatch.setattr(emitters, 'NATIVE', native)
        made = emitters.emitters_of(*shapes, threshold=1.0)
        if expected is None:
            assert made is None
            return
        assert len(made) == len(expected)
        for name in ('position', 'colour', 'intensity', 'source', 'near'):
            assert np.allclose(getattr(made, name), getattr(expected, name), rtol=1e-12, atol=1e-12), name

    def test_the_native_core_places_the_lights_where_it_is_there(self, monkeypatch):
        native = pytest.importorskip('opengl_render_core')
        asked = []

        class Native:
            @staticmethod
            def emitter_lights(*arguments):
                asked.append(len(arguments[0]))
                return native.emitter_lights(*arguments)

        monkeypatch.setattr(emitters, 'NATIVE', Native)
        assert len(found()) == 1
        assert asked == [1]


def lamps(*positions, intensity=1.0, colour=(4.0, 2.0, 1.0), source=0.1, near=0.0):
    """Emitters at ``positions``, alike unless ``intensity`` or ``colour`` gives one of each."""
    count = len(positions)
    return emitters.Emitters(np.array(positions, dtype=float), np.broadcast_to(np.asarray(colour, dtype=float), (count, 3)).copy(),
                             np.broadcast_to(np.asarray(intensity, dtype=float), (count,)).copy(), np.full(count, source), np.full(count, near))


class TestFarLightsMerged:
    """Lights farther from the eye than a distance become one for each cell of space (``Emitters.merged_beyond``)."""

    EYE = (0.0, 0.0, 0.0)

    def merged(self, held, distance=20.0):
        return held.merged_beyond(np.array(self.EYE), distance)

    def test_the_far_lights_of_one_cell_are_one_light(self):
        assert len(self.merged(lamps((41.0, 1.0, 1.0), (42.0, 1.0, 1.0), (41.0, 2.0, 1.0)))) == 1

    def test_the_near_lights_are_left_as_they_are(self):
        held = lamps((5.0, 0.0, 0.0), (5.5, 0.0, 0.0), (41.0, 1.0, 1.0), (42.0, 1.0, 1.0))
        found = self.merged(held)
        assert len(found) == 3
        near = found.position[np.linalg.norm(found.position, axis=1) < 20.0]
        assert sorted(near[:, 0].tolist()) == [5.0, 5.5]

    def test_far_lights_in_cells_apart_stay_apart(self):
        assert len(self.merged(lamps((41.0, 1.0, 1.0), (61.0, 1.0, 1.0)))) == 2

    def test_no_distance_merges_nothing(self):
        held = lamps((41.0, 1.0, 1.0), (42.0, 1.0, 1.0))
        assert held.merged_beyond(np.zeros(3), 0.0) is held

    def test_nothing_to_merge_answers_the_same_lights(self):
        held = lamps((41.0, 1.0, 1.0), (61.0, 1.0, 1.0))
        assert self.merged(held) is held

    def test_the_merged_light_gives_the_light_of_its_members(self):
        held = lamps((41.0, 1.0, 1.0), (42.0, 1.0, 1.0), intensity=(1.0, 3.0), colour=((4.0, 0.0, 0.0), (0.0, 4.0, 0.0)))
        found = self.merged(held)
        assert found.intensity.tolist() == [4.0]
        assert np.allclose(found.intensity[0] * found.colour[0], (4.0, 12.0, 0.0))

    def test_the_merged_light_is_at_the_centre_of_its_members_light(self):
        found = self.merged(lamps((41.0, 1.0, 1.0), (43.0, 1.0, 1.0), intensity=(1.0, 3.0)))
        assert np.allclose(found.position[0], (42.5, 1.0, 1.0))

    def test_the_merged_source_takes_in_its_members(self):
        found = self.merged(lamps((41.0, 1.0, 1.0), (43.0, 1.0, 1.0), source=0.1))
        assert found.source[0] == pytest.approx(1.1)

    def test_the_merged_light_reaches_no_farther_than_its_members_did(self):
        held = lamps(*[(41.0 + 0.2 * step, 1.0, 1.0) for step in range(10)])
        found = self.merged(held)
        spread = np.linalg.norm(held.position - found.position[0], axis=1).max()
        view = np.eye(4)
        assert found.rows(view)[0, lights.RANGE] == pytest.approx(held.rows(view)[:, lights.RANGE].max() + spread, rel=1e-5)

    def test_a_light_left_alone_reaches_as_far_as_before(self):
        held = lamps((41.0, 1.0, 1.0), (42.0, 1.0, 1.0), (61.0, 1.0, 1.0))
        found = self.merged(held)
        view = np.diag([2.0, 2.0, 2.0, 1.0])
        alone = found.rows(view)[np.argmax(found.position[:, 0]), lights.RANGE]
        assert alone == pytest.approx(held.rows(view)[2, lights.RANGE], rel=1e-6)

    def test_a_cell_is_merged_whole_or_not_at_all(self):
        """The cell the distance runs through is as it was, whichever of its lights are beyond it."""
        held = lamps((18.0, 5.0, 1.0), (19.5, 7.0, 1.0))  # 18.7 and 20.7 m away, in the cell from 16 to 20 by 4 to 8
        assert self.merged(held) is held

    def test_the_lights_of_a_joined_frame_keep_their_reach(self):
        found = self.merged(lamps((41.0, 1.0, 1.0), (42.0, 1.0, 1.0)))
        both = emitters.joined(found, lamps((0.0, 1.0, 0.0)))
        view = np.eye(4)
        assert both.rows(view)[0, lights.RANGE] == pytest.approx(found.rows(view)[0, lights.RANGE])
