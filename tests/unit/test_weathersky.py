"""The sky that follows a Weather's overcast: a panorama painted for each cover level, installed when the level changes (no GL)."""
import math

import numpy as np
import pytest

from OpenGLContext.scenegraph import dusksky
from OpenGLContext.scenegraph.hdrbackground import HDRBackground
from OpenGLContext.scenegraph.weather import Weather
from OpenGLContext.scenegraph.weathersky import WeatherSky


def painter(calls):
    def paint(overcast):
        calls.append(overcast)
        return np.full((4, 8, 3), overcast, np.float32)
    return paint


def test_the_background_is_given_the_sky_of_the_weathers_cover():
    calls = []
    weather = Weather(overcast=1.0)
    background = HDRBackground()
    WeatherSky(background, weather, painter(calls))
    assert calls == [1.0]
    assert background._equirect.max() == 1.0


def test_a_change_of_cover_installs_another_sky_and_the_same_cover_installs_none():
    calls = []
    weather = Weather(overcast=0.0)
    sky = WeatherSky(HDRBackground(), weather, painter(calls))
    assert sky.sync() is False
    weather.overcast = 1.0
    assert sky.sync() is True
    assert sky.sync() is False
    assert calls == [0.0, 1.0]


def test_covers_between_two_levels_take_the_nearer_level_and_a_level_is_painted_once():
    calls = []
    weather = Weather(overcast=0.0)
    sky = WeatherSky(HDRBackground(), weather, painter(calls), levels=4)
    for value in (0.1, 0.0, 0.3, 0.25, 0.0, 0.3):
        weather.overcast = value
        sky.sync()
    assert calls == [0.0, 0.25]


def test_a_repaint_paints_the_levels_in_use_again():
    calls = []
    weather = Weather(overcast=0.5)
    sky = WeatherSky(HDRBackground(), weather, painter(calls), levels=2)
    sky.repaint()
    assert calls == [0.5, 0.5]


def test_the_levels_run_from_clear_to_overcast():
    sky = WeatherSky(HDRBackground(), Weather(), painter([]), levels=4)
    assert [sky.cover_of(level) for level in range(5)] == [0.0, 0.25, 0.5, 0.75, 1.0]
    with pytest.raises(ValueError):
        WeatherSky(HDRBackground(), Weather(), painter([]), levels=0)


def test_the_dusk_panorama_paints_the_overcast_sky_the_weather_asks_for():
    weather = Weather(overcast=1.0)
    background = HDRBackground()
    WeatherSky(background, weather, lambda cover: dusksky.dusk_panorama(128, overcast=cover, stars=False))
    clear = dusksky.dusk_panorama(128, overcast=0.0, stars=False)
    assert not np.array_equal(background._equirect, clear)
    assert math.isfinite(float(background._equirect.mean()))
