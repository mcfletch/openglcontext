"""Which lights reach a pixel of a frame with many of them: reach, tile lists and the buffers' contents, with no device."""
import math

import numpy as np
import pytest

from OpenGLContext.testing.scaling import check_scaling, python_calls

from OpenGLContext.passes import webgpulights as lights
from OpenGLContext.passes import webgpuscene as scene
from tests.unit.requirednative import use_core

AREA = (0.0, 0.0, 640.0, 480.0)


def perspective(fov=1.0, aspect=640 / 480, near=0.1, far=100.0):
    """The projection as the engine stores it: row-vector, WebGPU's depth range."""
    f = 1.0 / np.tan(fov / 2.0)
    m = np.zeros((4, 4))
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = -1.0
    m[3, 2] = 2.0 * far * near / (near - far)
    return scene.webgpu_clip(m)


def orthographic(half=4.0):
    m = np.eye(4)
    m[0, 0] = 1.0 / (half * 640 / 480)
    m[1, 1] = 1.0 / half
    m[2, 2] = -0.01
    return m


def lamp(x=0.0, y=0.0, z=-5.0, intensity=1.0, **fields):
    fields.setdefault('attenuation', (0.0, 0.0, 1.0))
    return scene.LightRecord(kind=2, position=(x, y, z), intensity=intensity, **fields)


class TestReach:
    def test_a_directional_light_reaches_everywhere(self):
        assert math.isinf(lights.reach(scene.LightRecord(kind=1)))

    def test_an_inverse_square_light_reaches_where_it_falls_to_the_cutoff(self):
        record = lamp(intensity=4.0)
        distance = lights.reach(record)
        assert 4.0 / distance ** 2 == pytest.approx(lights.CUTOFF, rel=1e-6)

    def test_a_light_attenuated_by_a_constant_reaches_everywhere(self):
        assert math.isinf(lights.reach(lamp(attenuation=(1.0, 0.0, 0.0))))

    def test_a_range_ends_the_reach_early(self):
        assert lights.reach(lamp(intensity=4.0, light_range=3.0)) == 3.0

    def test_a_radius_ends_an_unattenuated_light(self):
        assert lights.reach(lamp(attenuation=(1.0, 0.0, 0.0), radius=7.0)) == 7.0

    def test_a_light_of_no_brightness_reaches_nowhere(self):
        assert lights.reach(lamp(intensity=0.0)) == 0.0

    def test_a_linear_attenuation_is_solved(self):
        record = lamp(intensity=2.0, attenuation=(1.0, 0.5, 0.0))
        distance = lights.reach(record)
        assert 2.0 / (1.0 + 0.5 * distance) == pytest.approx(lights.CUTOFF, rel=1e-6)

    def test_a_light_dimmer_than_its_attenuation_floor_passes_reaches_nowhere(self):
        assert lights.reach(lamp(intensity=0.001, attenuation_floor=10.0)) == 0.0


class TestStrongest:
    def test_few_lights_are_all_kept_in_order(self):
        records = [lamp(intensity=value) for value in (1.0, 5.0, 2.0)]
        assert lights.strongest(records, 3) == records

    def test_the_brightest_are_kept_in_their_own_order(self):
        records = [lamp(intensity=value) for value in (1.0, 5.0, 2.0, 9.0)]
        assert lights.strongest(records, 2) == [records[1], records[3]]

    def test_a_directional_light_is_kept_ahead_of_a_dimmer_point_light(self):
        records = [lamp(intensity=100.0), scene.LightRecord(kind=1, intensity=0.1), lamp(intensity=50.0), lamp(intensity=70.0)]
        assert lights.strongest(records, 2) == [records[0], records[1]]


class TestTiles:
    def test_a_light_in_front_of_the_camera_lists_in_the_tiles_it_covers(self):
        tiles = lights.bin_lights([lamp(0.0, 0.0, -5.0, intensity=0.5, light_range=0.2)], perspective(), AREA)
        listed = {(x, y) for y in range(tiles.grid[1]) for x in range(tiles.grid[0]) if tiles.lights_of(x, y)}
        assert listed
        assert (tiles.grid[0] // 2, tiles.grid[1] // 2) in listed
        assert (0, 0) not in listed and (tiles.grid[0] - 1, tiles.grid[1] - 1) not in listed

    def test_the_grid_has_a_tile_for_each_tile_pixels(self):
        tiles = lights.bin_lights([lamp()], perspective(), AREA)
        assert tiles.grid == (20, 15)
        assert tiles.words[1] == 2 * 300 + 1 and tiles.words[2] == len(tiles.lights_of(0, 0))

    @pytest.mark.parametrize('side', ['left', 'right', 'top', 'bottom'])
    def test_a_light_to_one_side_lists_in_tiles_on_that_side_only(self, side):
        x, y = {'left': (-2.0, 0.0), 'right': (2.0, 0.0), 'top': (0.0, 1.5), 'bottom': (0.0, -1.5)}[side]
        tiles = lights.bin_lights([lamp(x, y, -5.0, intensity=0.5, light_range=0.4)], perspective(), AREA)
        columns = [x_ for y_ in range(tiles.grid[1]) for x_ in range(tiles.grid[0]) if tiles.lights_of(x_, y_)]
        rows = [y_ for y_ in range(tiles.grid[1]) for x_ in range(tiles.grid[0]) if tiles.lights_of(x_, y_)]
        assert columns and rows
        centre_x, centre_y = tiles.grid[0] / 2, tiles.grid[1] / 2
        if side == 'left':
            assert max(columns) < centre_x
        elif side == 'right':
            assert min(columns) >= centre_x
        elif side == 'top':
            assert max(rows) < centre_y
        else:
            assert min(rows) >= centre_y

    def test_a_light_behind_the_camera_is_in_no_tile(self):
        tiles = lights.bin_lights([lamp(0.0, 0.0, 8.0, intensity=1.0, light_range=2.0)], perspective(), AREA)
        assert not any(tiles.lights_of(x, y) for x in range(tiles.grid[0]) for y in range(tiles.grid[1]))

    def test_a_light_beside_the_view_that_reaches_into_it_is_listed_at_the_edge(self):
        tiles = lights.bin_lights([lamp(-4.0, 0.0, -2.0, intensity=8.0, light_range=3.0)], perspective(), AREA)
        assert tiles.lights_of(0, tiles.grid[1] // 2) == [0]

    def test_a_directional_light_is_in_every_tile_ahead_of_the_others(self):
        records = [lamp(0.0, 0.0, -5.0, intensity=9.0, light_range=1.0), scene.LightRecord(kind=1)]
        tiles = lights.bin_lights(records, perspective(), AREA)
        assert all(len(tiles.lights_of(x, y)) >= 1 for x in range(tiles.grid[0]) for y in range(tiles.grid[1]))
        assert all(tiles.lights_of(x, y)[0] == 1 for x in range(tiles.grid[0]) for y in range(tiles.grid[1]))

    def test_a_tile_lists_every_light_that_reaches_it_however_many(self):
        records = [lamp(0.0, 0.0, -5.0, intensity=1.0 + at, light_range=50.0) for at in range(300)]
        tiles = lights.bin_lights(records, perspective(), AREA)
        middle = tiles.lights_of(tiles.grid[0] // 2, tiles.grid[1] // 2)
        assert len(middle) == 300
        assert middle[0] == 299 and middle[-1] == 0
        assert not tiles.dropped

    def test_the_weakest_lights_are_left_out_of_every_tile_where_the_budget_is_spent(self):
        records = [lamp(0.0, 0.0, -5.0, intensity=1.0 + at, light_range=50.0) for at in range(100)]
        tiles = lights.bin_lights(records, perspective(), AREA, budget=2 * 300 + 1 + 300 * 40)
        middle = tiles.lights_of(tiles.grid[0] // 2, tiles.grid[1] // 2)
        assert middle == list(range(99, 59, -1))
        assert tiles.dropped == 60 * 300

    def test_thousands_of_lights_that_reach_every_tile_of_a_4k_view_take_the_budget_and_no_more(self):
        records = [lamp(0.0, 0.0, -5.0, intensity=1.0 + at % 7, attenuation=(1.0, 0.0, 0.0)) for at in range(3000)]
        tiles = lights.bin_lights(records, perspective(), (0.0, 0.0, 3840.0, 2160.0))
        assert tiles.words.size <= lights.TILE_WORDS
        assert tiles.dropped > 0

    def test_every_tile_a_light_covers_lists_it_for_a_light_that_covers_the_view(self):
        tiles = lights.bin_lights([lamp(0.0, 0.0, -1.0, intensity=900.0)], perspective(), AREA)
        assert all(tiles.lights_of(x, y) == [0] for x in range(tiles.grid[0]) for y in range(tiles.grid[1]))

    def test_the_lights_of_an_orthographic_view_are_found_by_their_sides(self):
        records = [lamp(-3.0, 0.0, -1.0, intensity=0.5, light_range=0.5), lamp(3.0, 0.0, -1.0, intensity=0.5, light_range=0.5)]
        tiles = lights.bin_lights(records, orthographic(), AREA)
        middle = tiles.grid[1] // 2
        assert tiles.lights_of(4, middle) == [0]
        assert tiles.lights_of(tiles.grid[0] - 5, middle) == [1]
        assert tiles.lights_of(tiles.grid[0] // 2, middle) == []

    def test_a_view_that_is_not_a_plain_projection_lists_every_light_in_every_tile(self):
        skewed = perspective()
        skewed[0, 1] = 0.3
        tiles = lights.bin_lights([lamp(-4.0, 0.0, -2.0, intensity=0.5, light_range=0.1)], skewed, AREA)
        assert all(tiles.lights_of(x, y) == [0] for x in range(tiles.grid[0]) for y in range(tiles.grid[1]))

    def test_no_lights_make_empty_lists(self):
        tiles = lights.bin_lights([], perspective(), AREA)
        assert not any(tiles.lights_of(x, y) for x in range(tiles.grid[0]) for y in range(tiles.grid[1]))

    def test_the_view_in_a_part_of_the_target_is_tiled_by_its_own_size(self):
        tiles = lights.bin_lights([lamp()], perspective(), (100.0, 50.0, 320.0, 96.0))
        assert tiles.grid == (10, 3)

    def test_a_light_off_the_side_that_cannot_reach_in_is_in_no_tile(self):
        tiles = lights.bin_lights([lamp(-20.0, 0.0, -5.0, intensity=1.0, light_range=1.0)], perspective(), AREA)
        assert not any(tiles.lights_of(x, y) for x in range(tiles.grid[0]) for y in range(tiles.grid[1]))


class TestNativeTileLists:
    """A native ``tile_lists`` answers the start of each tile's list and then the lists; the words made of it are the NumPy ones."""

    @staticmethod
    def native_like(rects, ranked, grid_width, tiles):
        """What ``native/render_core``'s ``tile_lists`` answers: where each tile's list starts and ends, then the lists."""
        per_tile = [[] for _ in range(tiles)]
        for rect, light in zip(rects, ranked):
            for y in range(rect[2], rect[3] + 1):
                for x in range(rect[0], rect[1] + 1):
                    per_tile[y * grid_width + x].append(int(light))
        words = [tiles + 1]
        for found in per_tile:
            words.append(words[-1] + len(found))
        return np.array(words + [light for found in per_tile for light in found], dtype=np.uint32)

    def test_the_words_are_the_numpy_words(self, monkeypatch):
        records = [lamp(0.5 * index - 6.0, 0.3 * (index % 7) - 1.0, -3.0 - index, intensity=2.0 + index, light_range=4.0) for index in range(30)]
        records.append(scene.LightRecord(kind=1))
        wanted = lights.bin_lights(records, perspective(), AREA)
        assert len(wanted.words) > wanted.tiles
        calls = []

        class Native:
            @staticmethod
            def tile_lists(*arguments):
                calls.append(arguments)
                return TestNativeTileLists.native_like(*arguments)

        use_core(monkeypatch, Native)
        found = lights.bin_lights(records, perspective(), AREA)
        assert calls
        assert np.array_equal(found.words, wanted.words) and found.dropped == wanted.dropped


class TestPointsAreInTheirTiles:
    """A pixel lit by a light is in a tile the light lists, found by projecting points on the light's reach."""

    def test_the_pixels_a_light_reaches_are_in_tiles_that_list_it(self):
        rng = np.random.default_rng(5)
        projection = perspective()
        records = [lamp(float(x), float(y), float(z), intensity=float(i), light_range=float(r))
                   for x, y, z, i, r in zip(rng.uniform(-6, 6, 40), rng.uniform(-4, 4, 40), rng.uniform(-30, -2, 40),
                                            rng.uniform(0.5, 6, 40), rng.uniform(0.5, 4, 40), strict=True)]
        tiles = lights.bin_lights(records, projection, AREA)
        assert not tiles.dropped
        for _ in range(400):
            index = int(rng.integers(len(records)))
            record = records[index]
            offset = rng.normal(size=3)
            offset *= rng.uniform(0.0, 1.0) * lights.reach(record) / np.linalg.norm(offset)
            eye = np.array(record.position) + offset
            if eye[2] > -0.2:
                continue
            clip = np.append(eye, 1.0) @ projection
            ndc = clip[:2] / clip[3]
            pixel = ((ndc[0] * 0.5 + 0.5) * AREA[2], (0.5 - 0.5 * ndc[1]) * AREA[3])
            if not (0 <= pixel[0] < AREA[2] and 0 <= pixel[1] < AREA[3]):
                continue
            assert index in tiles.lights_of(int(pixel[0] // lights.TILE), int(pixel[1] // lights.TILE)), (index, pixel)


class TestViewLights:
    def test_a_view_of_few_lights_is_not_tiled(self):
        view = lights.view_lights([lamp()] * lights.TILED_FROM, perspective(), AREA)
        assert view.tiles is None and view.tile_base == scene.NO_TILES
        assert len(view.records) == lights.TILED_FROM * scene.LIGHT_BYTES

    def test_a_view_of_more_lights_is_tiled(self):
        view = lights.view_lights([lamp()] * (lights.TILED_FROM + 1), perspective(), AREA)
        assert view.tiles is not None and view.tile_base == 0
        assert view.count == lights.TILED_FROM + 1

    def test_binning_calls_no_function_for_each_light_and_tile(self):
        def prepare(n):
            rng = np.random.default_rng(1)
            records = [lamp(float(x), 1.0, float(z), intensity=5.0, light_range=4.0)
                       for x, z in zip(rng.uniform(-15, 15, n), rng.uniform(-40, -2, n), strict=True)]
            projection = perspective()

            def binned():
                lights.bin_lights(records, projection, (0.0, 0.0, 1920.0, 1080.0))
            return lambda: python_calls(binned, c_calls=True)

        check_scaling(prepare, n=100, most=4.5, measure='count')
