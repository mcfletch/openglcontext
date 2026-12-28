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


class Workers:
    """An executor that runs nothing until the test says, so that a paint can be seen to be waiting."""

    def __init__(self):
        self.queued = []

    def submit(self, function, *arguments):
        from concurrent.futures import Future

        future = Future()
        self.queued.append((future, function, arguments))
        return future

    def run(self):
        queued, self.queued = self.queued, []
        for future, function, arguments in queued:
            try:
                future.set_result(function(*arguments))
            except Exception as error:
                future.set_exception(error)


def test_with_workers_a_change_of_cover_keeps_the_sky_until_the_new_one_is_painted():
    calls = []
    workers = Workers()
    weather = Weather(overcast=0.0)
    background = HDRBackground()
    sky = WeatherSky(background, weather, painter(calls), levels=2, workers=workers)
    workers.run()
    assert sky.sync() is False
    weather.overcast = 1.0
    assert sky.sync() is False
    assert calls == [0.0]
    assert background._equirect.max() == 0.0
    workers.run()
    assert calls == [0.0, 1.0]
    assert sky.sync() is True
    assert background._equirect.max() == 1.0
    assert sky.sync() is False


def test_with_workers_the_first_sky_is_the_one_installed_on_construction_even_though_it_is_painted_at_once():
    calls = []
    background = HDRBackground()
    WeatherSky(background, Weather(overcast=1.0), painter(calls), workers=Workers())
    assert calls == [1.0]
    assert background._equirect.max() == 1.0


def test_warm_paints_every_level_so_that_a_later_change_of_cover_installs_at_once():
    calls = []
    workers = Workers()
    weather = Weather(overcast=0.0)
    sky = WeatherSky(HDRBackground(), weather, painter(calls), levels=2, workers=workers)
    sky.warm()
    workers.run()
    assert sorted(calls) == [0.0, 0.5, 1.0]
    weather.overcast = 1.0
    assert sky.sync() is True
    assert not workers.queued


def test_with_workers_a_repaint_keeps_the_sky_until_the_new_one_is_painted_and_drops_a_sky_painted_before_it():
    calls = []
    workers = Workers()
    weather = Weather(overcast=0.0)
    background = HDRBackground()
    sky = WeatherSky(background, weather, painter(calls), levels=2, workers=workers)
    sky.warm()
    sky.repaint()
    assert background._equirect.max() == 0.0
    workers.run()
    assert sky.sync() is True
    assert sky.sync() is False
    assert calls.count(0.0) == 2


def test_a_painter_that_raises_is_raised_where_the_sky_is_asked_for_and_asked_again_afterwards():
    workers = Workers()
    weather = Weather(overcast=0.0)
    fail = [False]

    def paint(overcast):
        if fail[0]:
            raise RuntimeError('no sky')
        return np.zeros((4, 8, 3), np.float32)

    sky = WeatherSky(HDRBackground(), weather, paint, levels=2, workers=workers)
    fail[0] = True
    weather.overcast = 1.0
    sky.sync()
    workers.run()
    with pytest.raises(RuntimeError):
        sky.sync()
    fail[0] = False
    assert sky.sync() is False
    workers.run()
    assert sky.sync() is True


def test_a_thread_pool_paints_off_the_calling_thread_and_the_sky_arrives_on_a_later_sync():
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    painted_on = []

    def paint(overcast):
        painted_on.append(threading.current_thread())
        return np.full((4, 8, 3), overcast, np.float32)

    weather = Weather(overcast=0.0)
    background = HDRBackground()
    with ThreadPoolExecutor(1) as workers:
        sky = WeatherSky(background, weather, paint, levels=2, workers=workers)
        weather.overcast = 1.0
        deadline = time.monotonic() + 10.0
        while not sky.sync():
            assert time.monotonic() < deadline
            time.sleep(0.005)
    assert background._equirect.max() == 1.0
    assert painted_on[-1] is not threading.current_thread()


def test_a_sky_painted_on_a_worker_arrives_prepared_for_the_environment_light():
    from OpenGLContext.passes.device import environmentprobe

    workers = Workers()
    weather = Weather(overcast=0.0)
    background = HDRBackground()
    sky = WeatherSky(background, weather, painter([]), levels=2, workers=workers)
    weather.overcast = 1.0
    sky.sync()
    workers.run()
    assert sky.sync() is True
    assert environmentprobe.prepared_panorama(background._equirect) is not None
