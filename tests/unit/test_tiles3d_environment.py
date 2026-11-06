"""A tileset's own sky, sun and haze: ``asset.extras.environment``."""
import json

import pytest

from OpenGLContext.loaders.tiles3d.environment import environment_nodes
from OpenGLContext.scenegraph.background import Background
from OpenGLContext.scenegraph.fog import Fog
from OpenGLContext.scenegraph.light import DirectionalLight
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
