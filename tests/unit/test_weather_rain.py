"""The block the rain streaks are drawn from (no device)."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpulights, webgpurain, webgpuscene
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


def test_the_lights_are_those_of_the_frame_up_to_the_eight_a_streak_is_lit_by():
    lights = [webgpuscene.LightRecord(kind=2, color=(1.0, 0.5, 0.2), position=(0.0, 3.0, -2.0)) for _ in range(10)]
    block = webgpurain.rain_block(frame(lights=lights), Weather(rainIntensity=1.0), 0.0)
    assert block[-96:] == lights[0].pack()
    assert len(block) == webgpurain.RAIN_BYTES


def test_a_disabled_node_shows_no_streaks_and_a_dry_one_shows_none():
    assert webgpurain.shown_streaks(Weather(rainIntensity=1.0, enabled=False)) == 0
    assert webgpurain.shown_streaks(Weather(rainIntensity=0.0)) == 0
    assert webgpurain.shown_streaks(Weather(rainIntensity=0.25)) == Weather(rainIntensity=0.25).streaks > 0


def test_a_weather_with_no_rain_draws_nothing_and_asks_for_no_draw():
    assert Weather().drawsNothing()
    assert Weather(rainIntensity=1.0, enabled=False).drawsNothing()
    assert not Weather(rainIntensity=0.1).drawsNothing()


def test_a_streak_is_never_less_than_a_pixel_wide_or_a_few_long_and_keeps_the_light_of_the_width_it_lacks():
    pixel = 2.0 * np.tan(np.radians(22.5)) / 1080.0
    near = webgpurain.streak_extent(2.0, pixel, 0.6)
    assert near == pytest.approx((webgpurain.STREAK_WIDTH, 0.6, 1.0))
    wide, long, share = webgpurain.streak_extent(30.0, pixel, 0.6)
    assert wide == pytest.approx(webgpurain.LEAST_PIXELS * 30.0 * pixel) and long == pytest.approx(0.6)
    assert share == pytest.approx(webgpurain.STREAK_WIDTH / wide) and 0.0 < share < 1.0
    assert webgpurain.streak_extent(300.0, pixel, 0.6)[2] == webgpurain.LEAST_SHARE
    _wide, far_long, _share = webgpurain.streak_extent(300.0, pixel, 0.6)
    assert far_long == pytest.approx(webgpurain.LEAST_LENGTH_PIXELS * 300.0 * pixel) and far_long > 0.6
    assert webgpurain.streak_extent(0.0, pixel, 0.6)[0] > 0.0


def test_the_far_box_is_wider_than_the_near_one_and_has_streaks_of_its_own():
    weather = Weather(rainIntensity=0.3, rainRadius=10.0)
    block = webgpurain.rain_block(frame(), weather, 0.0)
    offset = 2 * 64 + 5 * 16 + webgpurain.webgpunodes.DISPLAY_BYTES
    far = np.frombuffer(block[offset:offset + 16], np.float32)
    assert far[0] == pytest.approx(10.0 * webgpurain.FAR_RATIO) and far[1] == weather.streaks * webgpurain.FAR_SHARE
    assert far[2] == webgpurain.LEAST_LENGTH_PIXELS and far[3] == pytest.approx(webgpurain.LEAST_SHARE)
    assert webgpurain.streaks_drawn(weather) == weather.streaks + int(round(weather.streaks * webgpurain.FAR_SHARE))


def test_a_dry_or_disabled_node_draws_no_streaks_in_either_box():
    assert webgpurain.streaks_drawn(Weather(rainIntensity=0.0)) == 0
    assert webgpurain.streaks_drawn(Weather(rainIntensity=1.0, enabled=False)) == 0


def test_the_lights_that_light_the_rain_are_those_near_the_eye_and_not_the_first_to_be_listed():
    far = [webgpuscene.LightRecord(kind=2, intensity=70.0, position=(0.0, 3.0, -200.0 - index)) for index in range(8)]
    near = [webgpuscene.LightRecord(kind=2, intensity=70.0, position=(0.0, 3.0, -10.0 - index)) for index in range(3)]
    rows = webgpulights.rows_of(far + near)
    chosen = [each.pack() for each in webgpurain.lit_by(rows)]
    assert len(chosen) == webgpurain.LIGHTS and all(each.pack() in chosen for each in near)
    held = frame(lights=far[:webgpurain.LIGHTS])
    held.lamps = rows
    block = webgpurain.rain_block(held, Weather(rainIntensity=1.0), 0.0)
    packed = [block[-96 * (webgpurain.LIGHTS - at):][:96] for at in range(webgpurain.LIGHTS)]
    assert all(each.pack() in packed for each in near)


def test_a_directional_light_always_lights_the_rain_and_fewer_lights_than_the_most_are_all_kept():
    lamps = [webgpuscene.LightRecord(kind=2, intensity=70.0, position=(0.0, 3.0, -5.0)) for _ in range(12)]
    sun = webgpuscene.LightRecord(kind=1, intensity=0.01)
    assert sun.pack() in [each.pack() for each in webgpurain.lit_by(webgpulights.rows_of(lamps + [sun]))]
    assert [each.pack() for each in webgpurain.lit_by(webgpulights.rows_of(lamps[:3]))] == [each.pack() for each in lamps[:3]]


def test_the_sky_that_lights_the_rain_is_the_mean_radiance_of_the_environment_the_frame_has():
    held = frame()
    held.sky_light = (0.2, 0.1, 0.05)
    row = rows(webgpurain.rain_block(held, Weather(rainIntensity=1.0), 0.0))[4]
    assert row[1:].tolist() == pytest.approx([0.2 * webgpurain.SKY_SHARE, 0.1 * webgpurain.SKY_SHARE, 0.05 * webgpurain.SKY_SHARE])
    assert rows(webgpurain.rain_block(frame(), Weather(rainIntensity=1.0), 0.0))[4, 1:].tolist() == [0.0, 0.0, 0.0]
