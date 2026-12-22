"""A tileset's own sky, sun and haze: ``asset.extras.environment``."""
import json

import pytest

from OpenGLContext.loaders.tiles3d.environment import environment_nodes
from OpenGLContext.scenegraph.background import Background
from OpenGLContext.scenegraph.fog import Fog
from OpenGLContext.scenegraph.hdrbackground import HDRBackground
from OpenGLContext.scenegraph.light import DirectionalLight
from OpenGLContext.scenegraph.weather import Weather
from OpenGLContext.viewer.adapters.tiles import TilesAdapter

DUSK = {'environment': {
    'sky': [[0.12, 0.16, 0.30], [0.55, 0.38, 0.40], [0.95, 0.62, 0.38]],
    'ground': [[0.2, 0.18, 0.2], [0.35, 0.28, 0.28]],
    'light': {'direction': [-0.8, -0.3, -0.5], 'color': [1.0, 0.62, 0.34], 'intensity': 1.35},
    'fog': {'color': [0.52, 0.42, 0.46], 'range': 420.0}}}


def test_a_document_with_no_environment_makes_nothing():
    assert environment_nodes(None) == [] and environment_nodes({}) == [] and environment_nodes({'environment': 3}) == []


def test_an_environment_makes_a_sky_a_light_and_a_haze():
    sky, light, haze = environment_nodes(DUSK)
    assert isinstance(sky, Background) and isinstance(light, DirectionalLight) and isinstance(haze, Fog)
    assert [list(c) for c in sky.skyColor][0] == pytest.approx([0.12, 0.16, 0.30])
    assert list(light.direction) == pytest.approx([-0.8, -0.3, -0.5])
    assert light.intensity == pytest.approx(1.35) and haze.visibilityRange == pytest.approx(420.0)


@pytest.mark.parametrize('record', [
    {'sky': [[2.0, 0.0, 0.0]]}, {'sky': 'blue'}, {'light': {'direction': [0, 0, 0]}}, {'light': {'direction': [1, 2]}},
    {'light': {'direction': [0, -1, 0], 'intensity': -1}}, {'fog': {'color': [0.5, 0.5, 0.5], 'range': 0}}, {'fog': 'thick'}])
def test_a_part_that_cannot_be_used_is_left_out(record):
    assert environment_nodes({'environment': record}) == []


def test_the_adapter_mounts_what_the_root_document_names(tmp_path):
    (tmp_path / 'tileset.json').write_text(json.dumps({
        'asset': {'version': '1.1', 'extras': {'unit': 'metre', **DUSK}},
        'geometricError': 100.0,
        'root': {'boundingVolume': {'box': [0, 0, 0, 300, 0, 0, 0, 300, 0, 0, 0, 40]}, 'geometricError': 0.0}}))
    adapter = TilesAdapter()
    try:
        scene = adapter.load(str(tmp_path / 'tileset.json'))
        kinds = {type(node) for node in scene.group.children}
        assert {Background, DirectionalLight, Fog} <= kinds
    finally:
        adapter.shutdown()


def test_a_fog_carries_the_fields_of_its_medium():
    record = {'color': [0.1, 0.12, 0.2], 'range': 200.0, 'extinction': 0.02, 'heightFalloff': 0.04, 'baseHeight': 3.0,
              'anisotropy': 0.3, 'ambientIntensity': 0.2, 'aerialPerspective': 0.5, 'aerialDistanceScale': 2.0,
              'hazeSource': 'color', 'sunGlow': 0.0}
    haze, = environment_nodes({'environment': {'fog': record}})
    for name in ('extinction', 'heightFalloff', 'baseHeight', 'anisotropy', 'ambientIntensity', 'aerialPerspective',
                 'aerialDistanceScale', 'sunGlow'):
        assert getattr(haze, name) == pytest.approx(record[name]), name
    assert haze.hazeSource == 'color'


def test_a_fog_field_that_cannot_be_used_keeps_its_default():
    haze, = environment_nodes({'environment': {'fog': {
        'color': [0.1, 0.1, 0.2], 'range': 100.0, 'extinction': -1, 'heightFalloff': 'high', 'hazeSource': 'moon'}}})
    assert (haze.extinction, haze.heightFalloff, haze.hazeSource) == (0.0, 0.0, 'sky')


def test_a_weather_record_makes_a_weather_node():
    weather, = environment_nodes({'environment': {'weather': {
        'wetness': 0.7, 'puddles': 0.4, 'overcast': 0.3, 'rainIntensity': 0.0, 'puddleScale': 2.0}}})
    assert isinstance(weather, Weather)
    assert (weather.wetness, weather.puddles, weather.overcast, weather.puddleScale) == pytest.approx((0.7, 0.4, 0.3, 2.0))


@pytest.mark.parametrize('record', ['wet', {}, {'wetness': 2.0}, {'wetness': 'very'}])
def test_a_weather_record_with_nothing_usable_is_left_out(record):
    assert environment_nodes({'environment': {'weather': record}}) == []


def test_a_dusk_record_paints_the_sky_in_place_of_the_colour_bands():
    record = {'dusk': {'night': 1.0, 'cloud': 0.3, 'brightness': 0.5, 'width': 64}, 'sky': [[0.1, 0.1, 0.2]]}
    sky, = environment_nodes({'environment': record})
    assert isinstance(sky, HDRBackground)
    assert sky._equirect.shape == (32, 64, 3)


@pytest.mark.parametrize('record', ['night', {'width': 7}, {'width': 100000}, {'night': 'late'}])
def test_a_dusk_record_that_cannot_be_painted_leaves_the_colour_bands(record):
    sky, = environment_nodes({'environment': {'dusk': record, 'sky': [[0.1, 0.1, 0.2]]}})
    assert isinstance(sky, Background)


class TestADatasetSaysHowMuchMemoryItNeeds:
    def _load(self, tmp_path, extras, **named):
        (tmp_path / 'tileset.json').write_text(json.dumps({
            'asset': {'version': '1.1', 'extras': extras}, 'geometricError': 100.0,
            'root': {'boundingVolume': {'box': [0, 0, 0, 300, 0, 0, 0, 300, 0, 0, 0, 40]}, 'geometricError': 0.0}}))
        adapter = TilesAdapter(**named)
        adapter.load(str(tmp_path / 'tileset.json'))
        return adapter

    def test_the_declared_budget_is_used(self, tmp_path):
        adapter = self._load(tmp_path, {'memory': 1536})
        try:
            assert adapter.terrain.runtime.residency.memory_budget == 1536 * 1024 * 1024
        finally:
            adapter.shutdown()

    def test_a_budget_the_caller_chose_is_kept(self, tmp_path):
        adapter = self._load(tmp_path, {'memory': 1536}, memory=64 * 1024 * 1024)
        try:
            assert adapter.terrain.runtime.residency.memory_budget == 64 * 1024 * 1024
        finally:
            adapter.shutdown()

    @pytest.mark.parametrize('value', [0, -5, 'big', True, 1e9])
    def test_a_value_that_cannot_be_a_budget_is_ignored(self, tmp_path, value):
        adapter = self._load(tmp_path, {'memory': value})
        try:
            assert adapter.terrain.runtime.residency.memory_budget == 512 * 1024 * 1024
        finally:
            adapter.shutdown()
