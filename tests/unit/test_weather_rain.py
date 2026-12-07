"""The block the rain streaks are drawn from (no device)."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpurain, webgpuscene
from OpenGLContext.passes.webgpunodes import NodeFrame
from OpenGLContext.scenegraph.weather import Weather


def frame(camera=(3.0, 2.0, -5.0), lights=(), size=(1920, 1080)):
    view = np.eye(4)
    view[3, :3] = -np.asarray(camera)
    projection = np.diag([1.0, 2.0, -1.0, 0.0])
    projection[2, 3] = -1.0
    return NodeFrame(None, view, projection, webgpuscene.webgpu_clip(projection), 1.5, 0, True, False, (0, 0.0, (0.0, 0.0, 0.0)), size,
                     lights=lights, hdr=True, weather=True)


def rows(block):
    return np.frombuffer(block[2 * 64:2 * 64 + 5 * 16], np.float32).reshape(5, 4)


def test_the_block_is_the_size_the_shader_declares():
    assert len(webgpurain.rain_block(frame(), Weather(rainIntensity=1.0), 0.0)) == webgpurain.RAIN_BYTES


def test_the_block_holds_the_camera_in_the_world_and_the_box_the_rain_falls_through():
    found = rows(webgpurain.rain_block(frame(), Weather(rainIntensity=1.0, rainRadius=20.0), 0.0))
    assert found[0].tolist() == [3.0, 2.0, -5.0, 20.0]


def test_the_block_holds_the_fall_the_wind_the_clock_and_the_count():
    weather = Weather(rainIntensity=0.5, rainSpeed=10.0, rainLength=0.8, windDirection=(0, 0, 1), windSpeed=5.0)
    found = rows(webgpurain.rain_block(frame(), weather, 1030.0))
    assert found[1].tolist() == [10.0, pytest.approx(0.8), 6.0, weather.streaks]
    assert found[2, :2].tolist() == [0.0, 5.0]


def test_a_pixel_at_one_metre_is_smaller_in_a_taller_target():
    short = rows(webgpurain.rain_block(frame(size=(1920, 540)), Weather(rainIntensity=1.0), 0.0))[4, 0]
    tall = rows(webgpurain.rain_block(frame(size=(1920, 2160)), Weather(rainIntensity=1.0), 0.0))[4, 0]
    assert tall == pytest.approx(short / 4.0)


def test_the_display_has_no_fog_so_that_a_streak_is_not_mixed_with_its_colour():
    block = webgpurain.rain_block(frame(), Weather(rainIntensity=1.0), 0.0)
    display = np.frombuffer(block[2 * 64 + 5 * 16:2 * 64 + 5 * 16 + webgpurain.webgpunodes.DISPLAY_BYTES], np.float32)
    assert display.tolist() == [1.5, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def test_the_block_holds_no_lights_which_a_streak_reads_from_the_frames_tile_lists():
    lights = [webgpuscene.LightRecord(kind=2, color=(1.0, 0.5, 0.2), position=(0.0, 3.0, -2.0)) for _ in range(10)]
    block = webgpurain.rain_block(frame(lights=lights), Weather(rainIntensity=1.0), 0.0)
    assert len(block) == webgpurain.RAIN_BYTES == 2 * 64 + 5 * 16 + webgpurain.webgpunodes.DISPLAY_BYTES


def test_a_disabled_node_shows_no_streaks_and_a_dry_one_shows_none():
    assert webgpurain.shown_streaks(Weather(rainIntensity=1.0, enabled=False)) == 0
    assert webgpurain.shown_streaks(Weather(rainIntensity=0.0)) == 0
    assert webgpurain.shown_streaks(Weather(rainIntensity=0.25)) == Weather(rainIntensity=0.25).streaks > 0


def test_a_weather_with_no_rain_draws_nothing_and_asks_for_no_draw():
    assert Weather().drawsNothing()
    assert Weather(rainIntensity=1.0, enabled=False).drawsNothing()
    assert not Weather(rainIntensity=0.1).drawsNothing()
