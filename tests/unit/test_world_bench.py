"""WorldWalk and the run of the streaming bench: the walk's arithmetic without a window, and one tiny walk on a software Vulkan device."""
import math

import numpy as np
import pytest

import json

from OpenGLContext.world.bench import EYE_HEIGHT, WalkConfig, WorldWalk, build_parser, main, run, showcase_materials
from OpenGLContext.world.blocks import ROLES_WITHOUT_WALL


class Clock:
    """A clock that moves by ``step`` seconds each time it is read."""

    def __init__(self, step):
        self.now, self.step = 0.0, step

    def __call__(self):
        self.now += self.step
        return self.now


class TestTheWalk:

    def test_the_camera_walks_the_street_at_the_pace_asked_for_at_eye_height(self):
        walk = WorldWalk(WalkConfig(speed=10.0, seconds=30.0))
        assert np.allclose(walk.eye_at(0.0), (0.0, EYE_HEIGHT, 0.0))
        assert np.allclose(walk.eye_at(12.0), (120.0, EYE_HEIGHT, 0.0))
        assert np.allclose(walk.eye_at(1000.0), (300.0, EYE_HEIGHT, 0.0)), 'at the end it stays'

    def test_the_camera_faces_along_the_street(self):
        walk = WorldWalk(WalkConfig(speed=10.0, seconds=30.0))
        assert walk.yaw_at(5.0) == pytest.approx(-math.pi / 2)

    def test_the_loop_draws_each_frame_where_the_clock_puts_the_camera(self):
        walk = WorldWalk(WalkConfig(speed=10.0, seconds=1.0))
        drawn = []
        times = list(walk.frames(lambda eye, yaw: drawn.append(eye[0]), now=Clock(0.25)))
        assert times[0] == 0.0 and all(a < b for a, b in zip(times, times[1:]))
        assert len(drawn) == len(times) >= 3
        assert drawn == pytest.approx([10.0 * t for t in times])

    def test_a_slow_frame_is_a_longer_step(self):
        walk = WorldWalk(WalkConfig(speed=10.0, seconds=1.0))
        slow = list(walk.frames(lambda eye, yaw: None, now=Clock(0.6)))
        quick = list(walk.frames(lambda eye, yaw: None, now=Clock(0.1)))
        assert len(slow) < len(quick)

    def test_the_generator_holds_a_window_of_the_size_asked_for(self):
        for side in (1, 2, 3, 4):
            generator = WorldWalk(WalkConfig(tiles=side)).generator({})
            assert len(list(generator.keys_near(np.array([10.0, 1.7, 0.0]), 1.0))) == side * side

    def test_the_generator_builds_for_the_configuration(self):
        generator = WorldWalk(WalkConfig(edge=64.0, levels=2, seed=7)).generator({})
        maker = generator.author.maker
        assert (maker.edge, maker.levels, maker.seed) == (64.0, 2, 7)
        assert generator.grid.edge == 64.0


def test_the_showcase_materials_name_every_role_of_a_block():
    materials = showcase_materials()
    assert set(ROLES_WITHOUT_WALL) | {'ground', 'pad', 'brick', 'concrete_wall'} <= set(materials)


@pytest.fixture(scope='module')
def software():
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def test_a_walk_over_two_tiles_streams_them_and_reports_what_was_drawn(software):
    config = WalkConfig(tiles=2, speed=60.0, seconds=2.0, size=(96, 54), rays=False, software=True)
    result = run(config, say=lambda line: None)
    figures, frames = result['summary'], result['frames']
    assert figures['frames'] == len(frames) >= 3
    assert figures['tiles'] == 4
    assert figures['tiles_arrived'] >= 1 and figures['tiles_dropped'] >= 1, 'the camera crossed a tile boundary'
    assert figures['triangles_median'] > 10_000 and figures['draws_median'] > 0
    assert figures['memory_mb'] > 0.0 and figures['gpu_median_ms'] > 0.0
    assert all(frame['tiles'] <= 4 for frame in frames), 'only the window is ever drawn'


def test_the_ray_scene_of_a_walk_holds_the_triangles_of_its_tiles(software):
    config = WalkConfig(tiles=1, speed=1.0, seconds=1.0, size=(96, 54), rays=True, software=True)
    figures = run(config, say=lambda line: None)['summary']
    assert figures['traced_median'] > 10_000 and figures['placed_median'] >= 5
    assert figures['structures_mb'] > 0.0 and figures['scratch_mb'] > 0.0, 'the acceleration structures and their scratch memory are counted'


def test_the_command_prints_a_row_for_each_window_and_writes_every_frame(software, tmp_path, capsys):
    out = tmp_path / 'walk.json'
    assert main(['--tiles', '1', '2', '--seconds', '1', '--speed', '30', '--size', '96x54', '--software', '--no-rays', '--json', str(out)]) == 0
    rows = [line.split() for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert rows[0][0] == 'tiles' and [row[0] for row in rows[1:]] == ['1', '4']
    runs = json.loads(out.read_text())
    assert [each['summary']['tiles'] for each in runs] == [1, 4]
    assert runs[0]['frames'][0].keys() >= {'record_ms', 'gpu_ms', 'triangles', 'traced', 'structures'}


def test_the_command_line_defaults_to_the_curve_of_1_4_9_and_16_tiles():
    options = build_parser().parse_args([])
    assert options.tiles == [1, 2, 3, 4] and options.levels == 1 and options.processes == 0
