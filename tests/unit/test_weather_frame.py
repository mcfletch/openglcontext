"""What the renderer reads of the weather: the frame block, the option, the material's opt-out and the ray hit (no device)."""
import numpy as np
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import pbrpass, webgpurays, webgpuscene, webgpuweather
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.weather import Weather


def words(block):
    return np.frombuffer(block, np.float32).reshape(2, 4)


def test_no_weather_is_a_block_of_zeros():
    assert webgpuweather.frame_block(None, 5.0) == bytes(webgpuweather.WEATHER_BYTES)
    assert not webgpuweather.frame_block(None, 5.0).strip(b'\0')


def test_the_block_carries_the_strengths_the_puddle_frequency_and_the_wind():
    block = webgpuweather.frame_block(Weather(wetness=0.5, puddles=0.25, rainIntensity=0.75, puddleScale=4.0,
                                              windDirection=(0, 0, 1), windSpeed=6.0, clock=3.0), 99.0)
    assert len(block) == webgpuweather.WEATHER_BYTES
    assert words(block).tolist() == [[0.5, 0.25, 0.75, 3.0], [0.25, 0.0, 6.0, 1.0]]


def test_the_clock_is_the_engines_where_the_node_holds_none_and_wraps_to_keep_its_precision():
    assert words(webgpuweather.frame_block(Weather(), 12.5))[0, 3] == 12.5
    assert words(webgpuweather.frame_block(Weather(), 1024.0 * 7 + 2.0))[0, 3] == 2.0


def test_a_disabled_node_is_no_weather():
    assert webgpuweather.frame_block(Weather(wetness=1.0, enabled=False), 0.0) == bytes(webgpuweather.WEATHER_BYTES)


def test_the_frame_block_holds_the_weather_before_the_environment_turn():
    assert webgpuscene.FRAME_BYTES % 16 == 0
    block = webgpuscene.pack_frame(np.eye(4), [], (0, 0, 0), 1.0, 0, True, weather=webgpuweather.frame_block(Weather(wetness=1.0), 0.0))
    assert len(block) == webgpuscene.FRAME_BYTES
    #: The three rows of the environment's turn, the last of the block.
    turn = 3 * 16
    place = slice(-turn - webgpuweather.WEATHER_BYTES, -turn)
    assert words(block[place])[0, 0] == 1.0
    assert not webgpuscene.pack_frame(np.eye(4), [], (0, 0, 0), 1.0, 0, True)[place].strip(b'\0')


def test_the_option_is_off_unless_asked_for(monkeypatch):
    monkeypatch.delenv('OPENGLCONTEXT_WEATHER', raising=False)
    renderoptions.reset_env_cache()
    assert not webgpuweather.enabled(ContextDefinition())
    assert webgpuweather.enabled(ContextDefinition(weather=True))
    monkeypatch.setenv('OPENGLCONTEXT_WEATHER', '1')
    renderoptions.reset_env_cache()
    assert webgpuweather.enabled(ContextDefinition())
    assert not webgpuweather.enabled(ContextDefinition(weather=False))


def test_the_option_is_one_of_the_environment_variables_a_capture_pins():
    assert 'OPENGLCONTEXT_WEATHER' in renderoptions.ENVIRONMENT


def test_the_weather_found_is_the_first_enabled_one_among_the_layer_nodes():
    wet = Weather(wetness=1.0)
    assert webgpuweather.weather_of([(object(), None), (Weather(enabled=False), None), (wet, None)]) is wet
    assert webgpuweather.weather_of([(object(), None)]) is None


def test_a_material_takes_the_weather_unless_it_says_not():
    assert PhysicalMaterial().wettable
    assert not pbrpass._material_factors(PhysicalMaterial())['flags'] & pbrpass.DRY_BIT
    assert pbrpass._material_factors(PhysicalMaterial(wettable=False))['flags'] & pbrpass.DRY_BIT


def test_a_ray_hit_on_a_dry_material_says_so():
    def record(material):
        tail = webgpuscene.object_tail(pbrpass._material_factors(material), 1.0, 0, False)
        mapping = np.zeros(webgpuscene.MAPPING_BYTES // 4, np.float32)
        mapping[webgpurays._FLAGS_AT // 4] = pbrpass._material_factors(material)['flags']
        found = webgpurays.hit_record(webgpurays.HitMaterial(tail, mapping.tobytes(), None), 0, 0, {})
        return np.frombuffer(found, np.float32, 4)

    assert record(PhysicalMaterial())[3] == 0.0
    assert record(PhysicalMaterial(wettable=False))[3] == 1.0
