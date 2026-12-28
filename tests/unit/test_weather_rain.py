"""The block the rain streaks are drawn from (no device)."""
import numpy as np
import pytest

from OpenGLContext.passes.device import raindrawer, framescene
from OpenGLContext.passes.device.nodedrawers import NodeFrame
from OpenGLContext.scenegraph.weather import Weather


def frame(camera=(3.0, 2.0, -5.0), lights=(), size=(1920, 1080)):
    view = np.eye(4)
    view[3, :3] = -np.asarray(camera)
    projection = np.diag([1.0, 2.0, -1.0, 0.0])
    projection[2, 3] = -1.0
    return NodeFrame(None, view, projection, framescene.device_clip(projection), 1.5, 0, True, False, (0, 0.0, (0.0, 0.0, 0.0)), size,
                     lights=lights, hdr=True, weather=True)


def rows(block):
    return np.frombuffer(block[2 * 64:2 * 64 + 5 * 16], np.float32).reshape(5, 4)


def test_the_block_is_the_size_the_shader_declares():
    assert len(raindrawer.rain_block(frame(), Weather(rainIntensity=1.0), 0.0)) == raindrawer.RAIN_BYTES


def test_the_block_holds_the_camera_in_the_world_and_the_box_the_rain_falls_through():
    found = rows(raindrawer.rain_block(frame(), Weather(rainIntensity=1.0, rainRadius=20.0), 0.0))
    assert found[0].tolist() == [3.0, 2.0, -5.0, 20.0]


def test_the_block_holds_the_fall_the_wind_the_clock_and_the_count():
    weather = Weather(rainIntensity=0.5, rainSpeed=10.0, rainLength=0.8, windDirection=(0, 0, 1), windSpeed=5.0)
    found = rows(raindrawer.rain_block(frame(), weather, 1030.0))
    assert found[1].tolist() == [10.0, pytest.approx(0.8), 6.0, weather.streaks]
    assert found[2, :2].tolist() == [0.0, 5.0]


def test_a_pixel_at_one_metre_is_smaller_in_a_taller_target():
    short = rows(raindrawer.rain_block(frame(size=(1920, 540)), Weather(rainIntensity=1.0), 0.0))[4, 0]
    tall = rows(raindrawer.rain_block(frame(size=(1920, 2160)), Weather(rainIntensity=1.0), 0.0))[4, 0]
    assert tall == pytest.approx(short / 4.0)


def test_the_display_has_no_fog_so_that_a_streak_is_not_mixed_with_its_colour():
    block = raindrawer.rain_block(frame(), Weather(rainIntensity=1.0), 0.0)
    display = np.frombuffer(block[2 * 64 + 5 * 16:2 * 64 + 5 * 16 + raindrawer.nodedrawers.DISPLAY_BYTES], np.float32)
    assert display.tolist() == [1.5, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def test_the_block_holds_no_lights_which_a_streak_reads_from_the_frames_tile_lists():
    lights = [framescene.LightRecord(kind=2, color=(1.0, 0.5, 0.2), position=(0.0, 3.0, -2.0)) for _ in range(10)]
    block = raindrawer.rain_block(frame(lights=lights), Weather(rainIntensity=1.0), 0.0)
    assert len(block) == raindrawer.RAIN_BYTES == 2 * 64 + 5 * 16 + raindrawer.nodedrawers.DISPLAY_BYTES + 16, 'the far box and no lights'


def test_a_disabled_node_shows_no_streaks_and_a_dry_one_shows_none():
    assert raindrawer.shown_streaks(Weather(rainIntensity=1.0, enabled=False)) == 0
    assert raindrawer.shown_streaks(Weather(rainIntensity=0.0)) == 0
    assert raindrawer.shown_streaks(Weather(rainIntensity=0.25)) == Weather(rainIntensity=0.25).streaks > 0


def test_a_weather_with_no_rain_draws_nothing_and_asks_for_no_draw():
    assert Weather().drawsNothing()
    assert Weather(rainIntensity=1.0, enabled=False).drawsNothing()
    assert not Weather(rainIntensity=0.1).drawsNothing()


def test_a_streak_is_never_less_than_a_pixel_wide_or_a_few_long_and_keeps_the_light_of_the_width_it_lacks():
    pixel = 2.0 * np.tan(np.radians(22.5)) / 1080.0
    near = raindrawer.streak_extent(2.0, pixel, 0.6)
    assert near == pytest.approx((raindrawer.STREAK_WIDTH, 0.6, 1.0))
    wide, long, share = raindrawer.streak_extent(30.0, pixel, 0.6)
    assert wide == pytest.approx(raindrawer.LEAST_PIXELS * 30.0 * pixel) and long == pytest.approx(0.6)
    assert share == pytest.approx(raindrawer.STREAK_WIDTH / wide) and 0.0 < share < 1.0
    assert raindrawer.streak_extent(300.0, pixel, 0.6)[2] == raindrawer.LEAST_SHARE
    _wide, far_long, _share = raindrawer.streak_extent(300.0, pixel, 0.6)
    assert far_long == pytest.approx(raindrawer.LEAST_LENGTH_PIXELS * 300.0 * pixel) and far_long > 0.6
    assert raindrawer.streak_extent(0.0, pixel, 0.6)[0] > 0.0


def test_the_far_box_is_wider_than_the_near_one_and_has_streaks_of_its_own():
    weather = Weather(rainIntensity=0.3, rainRadius=10.0)
    block = raindrawer.rain_block(frame(), weather, 0.0)
    offset = 2 * 64 + 5 * 16 + raindrawer.nodedrawers.DISPLAY_BYTES
    far = np.frombuffer(block[offset:offset + 16], np.float32)
    assert far[0] == pytest.approx(10.0 * raindrawer.FAR_RATIO) and far[1] == weather.streaks * raindrawer.FAR_SHARE
    assert far[2] == raindrawer.LEAST_LENGTH_PIXELS and far[3] == pytest.approx(raindrawer.LEAST_SHARE)
    assert raindrawer.streaks_drawn(weather) == weather.streaks + int(round(weather.streaks * raindrawer.FAR_SHARE))


def test_a_dry_or_disabled_node_draws_no_streaks_in_either_box():
    assert raindrawer.streaks_drawn(Weather(rainIntensity=0.0)) == 0
    assert raindrawer.streaks_drawn(Weather(rainIntensity=1.0, enabled=False)) == 0


def test_the_sky_that_lights_the_rain_is_the_mean_radiance_of_the_environment_the_frame_has():
    held = frame()
    held.sky_light = (0.2, 0.1, 0.05)
    row = rows(raindrawer.rain_block(held, Weather(rainIntensity=1.0), 0.0))[4]
    assert row[1:].tolist() == pytest.approx([0.2 * raindrawer.SKY_SHARE, 0.1 * raindrawer.SKY_SHARE, 0.05 * raindrawer.SKY_SHARE])
    assert rows(raindrawer.rain_block(frame(), Weather(rainIntensity=1.0), 0.0))[4, 1:].tolist() == [0.0, 0.0, 0.0]
