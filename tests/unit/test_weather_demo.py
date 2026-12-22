"""oglc-weather-demo: the street at dusk and the keys that change its weather."""
import tomllib
from pathlib import Path

import pytest

from OpenGLContext.bin import weather_demo
from OpenGLContext.bin.weather_demo import EASE, STATES, WeatherDemo
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.weather import Weather


@pytest.fixture(scope='module')
def demo():
    return WeatherDemo('dry')


def test_the_scene_has_one_weather_and_at_most_eight_lights(demo):
    weathers = [node for node in demo.children if isinstance(node, Weather)]
    assert weathers == [demo.weather]
    lights = [node for node in demo.children if isinstance(node, (basenodes.PointLight, basenodes.DirectionalLight, basenodes.SpotLight))]
    assert 3 <= len(lights) <= 8


def test_the_neon_and_the_windows_are_not_wettable(demo):
    for name in ('magenta', 'cyan', 'red', 'windows', 'skyline', 'sign', 'headlamp', 'lamp'):
        assert not demo.street.materials[name].wettable, name
    for name in ('road', 'paving', 'brick', 'concrete', 'wood', 'car'):
        assert demo.street.materials[name].wettable, name


def test_the_demo_starts_in_the_state_asked_for():
    started = WeatherDemo('storm')
    assert (started.weather.wetness, started.weather.rainIntensity, started.weather.windSpeed) == (
        STATES['storm'].wetness, STATES['storm'].rainIntensity, STATES['storm'].windSpeed)


def test_each_key_chooses_a_state():
    found = WeatherDemo('dry')
    assert [found.press(key) for key in '1234'] == ['weather: dry', 'weather: wet', 'weather: rain', 'weather: storm']
    assert found.state == 'storm'


def test_a_key_the_demo_does_not_use_says_nothing():
    found = WeatherDemo('dry')
    assert found.press('q') == '' and found.state == 'dry'


def test_the_weather_eases_to_its_state_and_stops():
    found = WeatherDemo('dry')
    found.press('4')
    assert found.step(1.0)
    middle = found.weather.rainIntensity
    assert 0.0 < middle < 1.0
    for _ in range(40):
        found.step(EASE / 4)
    assert found.weather.rainIntensity == STATES['storm'].rainIntensity
    assert found.weather.windSpeed == STATES['storm'].windSpeed
    assert not found.step(1.0)


def test_the_weather_eases_down_again():
    found = WeatherDemo('storm')
    found.press('1')
    found.step(EASE)
    assert found.weather.wetness < STATES['storm'].wetness


def test_the_help_names_every_key():
    assert all(key in WeatherDemo.help() for key in WeatherDemo.KEYS)


def test_the_command_is_installed():
    project = tomllib.loads((Path(__file__).resolve().parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))
    assert project['project']['scripts']['oglc-weather-demo'] == 'OpenGLContext.bin.weather_demo:main'


def test_the_command_line_sets_the_starting_weather_and_the_rays():
    options = weather_demo.arguments(['--weather', 'rain', '--no-rays', '--render-scale', '0.5'])
    assert (options.weather, options.no_rays, options.render_scale, options.api) == ('rain', True, 0.5, 'vulkan')
    fields = weather_demo.definition_fields(options)
    assert fields['weather'] and 'rayTracedReflections' not in fields and fields['temporalAA'] == 'taau'
    assert weather_demo.definition_fields(weather_demo.arguments([]))['rayTracedReflections']


def test_help_prints_usage_and_opens_no_window(capsys):
    with pytest.raises(SystemExit):
        weather_demo.main(['--help'])
    assert 'keys:' in capsys.readouterr().out


def test_the_street_draws_wet_with_the_rain_on_vulkan():
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    found = WeatherDemo('storm')
    found.weather.clock = 2.0
    with scene_context(found.children, size=(160, 90), api='vulkan', software=True, weather=True) as context:
        for _ in range(2):
            picture = drawn_image(context)
    assert picture.std() > 10
