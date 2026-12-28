"""The Weather node: its fields, what the renderer reads of them, and X3D (no GL)."""
import math

import pytest
from vrml import x3d

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.scenegraph import X3DScene
from OpenGLContext.scenegraph.weather import RAIN_STREAKS, Weather, bound_weather


def test_the_fields_have_their_documented_defaults():
    node = Weather()
    assert (node.wetness, node.puddles, node.rainIntensity, node.windSpeed) == (0.0, 0.0, 0.0, 0.0)
    assert (node.rainSpeed, node.rainLength, node.rainRadius, node.puddleScale) == (9.0, 0.6, 14.0, 3.5)
    assert node.clock == -1.0 and node.enabled
    assert node.overcast == 0.0
    assert node.streaks == 0


def test_the_strengths_are_held_to_zero_and_one():
    node = Weather(wetness=3.0, puddles=-1.0, rainIntensity=math.nan)
    assert (node.wet, node.puddled, node.rain) == (1.0, 0.0, 0.0)
    assert (Weather(overcast=2.0).cloud_cover, Weather(overcast=-1.0).cloud_cover, Weather(overcast=0.4).cloud_cover) == (1.0, 0.0, 0.4)


def test_the_streaks_scale_with_the_rain():
    assert Weather(rainIntensity=1.0).streaks == RAIN_STREAKS
    assert Weather(rainIntensity=0.5).streaks == RAIN_STREAKS // 2


def test_the_wind_blows_along_the_ground_at_its_speed():
    node = Weather(windDirection=(3.0, 5.0, 4.0), windSpeed=10.0)
    assert node.wind == pytest.approx((6.0, 8.0))


def test_a_wind_with_no_horizontal_direction_does_not_blow():
    assert Weather(windDirection=(0.0, 1.0, 0.0), windSpeed=10.0).wind == (0.0, 0.0)


def test_the_clock_is_the_engines_unless_it_is_held():
    assert Weather().time_at(12.5) == 12.5
    assert Weather(clock=3.0).time_at(12.5) == 3.0


def test_the_puddle_spacing_falls_back_where_it_is_not_positive():
    assert Weather(puddleScale=0.0).spacing == 3.5
    assert Weather(puddleScale=8.0).spacing == 8.0


def test_the_first_enabled_weather_applies():
    off, on, later = Weather(enabled=False), Weather(wetness=0.5), Weather(wetness=1.0)
    assert bound_weather([off, on, later]) is on
    assert bound_weather([off]) is None
    assert bound_weather([]) is None


def test_the_node_is_in_the_basenodes_namespace():
    assert basenodes.Weather is Weather


def test_x3d_writes_and_reads_the_node():
    node = Weather(wetness=0.6, puddles=0.4, rainIntensity=0.8, windDirection=(0, 0, 1), windSpeed=7.0, clock=2.0, overcast=0.7)
    text = x3d.dumps(X3DScene(children=[node]), encoding='xml')
    assert 'Weather' in text
    back = Loader.loads(text.encode(), 'weather.x3d').children[0]
    assert isinstance(back, Weather)
    assert (back.wetness, back.puddles, back.rainIntensity, back.windSpeed, back.clock, back.overcast) == pytest.approx((0.6, 0.4, 0.8, 7.0, 2.0, 0.7))
    assert tuple(back.windDirection) == (0.0, 0.0, 1.0)


def test_x3d_writes_and_reads_a_material_that_is_not_wettable():
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    material = PhysicalMaterial(wettable=False)
    scene = X3DScene(children=[basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=basenodes.Box())])
    back = Loader.loads(x3d.dumps(scene, encoding='xml').encode(), 'dry.x3d').children[0].appearance.material
    assert back.wettable is False
