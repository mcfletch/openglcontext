"""Probe grids authored in a model: the ``probegrid`` hook kind.

Each test writes a document with :mod:`OpenGLContext.loaders.gltf.writer` and reads it back; no GL.
"""
import logging

import numpy as np
import pytest

from OpenGLContext.loaders import gltf, probegridfile
from OpenGLContext.loaders.gltf import hooks
from OpenGLContext.loaders.gltf.writer import SceneNode, write_glb
from OpenGLContext.scenegraph import probegridhooks
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid


def probes(count, seed=4):
    stored = np.random.default_rng(seed).uniform(0.0, 0.3, (count, 9, 3)).astype('f4')
    stored[:, 0] += 1.0
    return stored


def uri(counts, values=None, visibility=False):
    count = counts[0] * counts[1] * counts[2]
    if visibility:
        return probegridfile.data_uri(probegridfile.encode_visibility(counts, np.full((count, 8, 8, 2), 3.0, 'f4')))
    return probegridfile.data_uri(probegridfile.encode_irradiance(counts, probes(count) if values is None else values))


def grids(node, found=None):
    found = [] if found is None else found
    if isinstance(node, LightProbeGrid):
        found.append(node)
    for child in getattr(node, 'children', None) or []:
        grids(child, found)
    return found


def load(tag, **placement):
    return gltf.load_gltf(write_glb(SceneNode(name='room', extras={'OGLC_hook': tag}, **placement)))


def test_the_kind_ships_registered_without_being_imported():
    assert hooks.registered('probegrid') is not None


def test_a_tagged_node_is_a_grid_with_the_parameters_and_data_the_tag_gives():
    scene = load({'kind': 'probegrid', 'size': [6, 3, 4], 'resolution': [3, 2, 2], 'bias': 0.3, 'intensity': 1.5,
                  'interpolation': 'TETRAHEDRAL', 'irradiance': uri((3, 2, 2)),
                  'visibility': uri((3, 2, 2), visibility=True)}, translation=(5.0, 1.0, 0.0))
    found, = grids(scene.group)
    assert tuple(found.size) == (6.0, 3.0, 4.0) and found.counts == (3, 2, 2)
    assert found.bias == pytest.approx(0.3) and found.intensity == pytest.approx(1.5) and found.tetrahedral
    assert found.filled and found.visibility_tiles is not None
    assert found.coefficients == pytest.approx(probes(12), abs=2e-3)
    assert tuple(found.center) == (0.0, 0.0, 0.0)
    assert tuple(scene.getDEF('room').translation) == pytest.approx((5.0, 1.0, 0.0))


def test_the_shorthand_is_an_empty_grid_with_every_default():
    found, = grids(load('probegrid').group)
    assert not found.filled and found.counts == (5, 3, 5) and found.enabled


def test_a_grid_the_writer_describes_loads_back_as_it_was():
    original = LightProbeGrid(size=(4, 2, 2), resolution=(3, 2, 2), bias=0.5, intensity=2.0)
    original.set_probes(probes(12), np.full((12, 8, 8, 2), 2.0, 'f4'))
    scene = load(probegridhooks.hook_for(original))
    found, = grids(scene.group)
    assert found.counts == (3, 2, 2) and found.bias == pytest.approx(0.5) and found.intensity == pytest.approx(2.0)
    assert found.coefficients == pytest.approx(original.coefficients, abs=2e-3)
    assert found.visibility_tiles == pytest.approx(original.visibility_tiles, abs=5e-3)


def test_a_grid_with_no_data_is_written_without_any():
    block = probegridhooks.hook_for(LightProbeGrid(size=(4, 2, 2), resolution=(3, 2, 2)))
    assert block['kind'] == 'probegrid' and 'irradiance' not in block and 'visibility' not in block


def test_only_what_differs_from_a_default_is_written():
    block = probegridhooks.hook_for(LightProbeGrid())
    assert block == {'kind': 'probegrid', 'size': [8.0, 4.0, 8.0], 'resolution': [5, 3, 5]}


def test_a_value_that_is_not_usable_is_reported_and_left_at_its_default(caplog):
    with caplog.at_level(logging.WARNING):
        found, = grids(load({'kind': 'probegrid', 'bias': 'near', 'resolution': [0, 2, 2],
                             'interpolation': 'CUBIC', 'size': 'wide'}).group)
    assert found.bias == pytest.approx(0.2) and found.counts == (1, 2, 2) and not found.tetrahedral
    assert tuple(found.size) == (8.0, 4.0, 8.0)
    assert 'bias' in caplog.text and 'size' in caplog.text


def test_data_that_does_not_read_leaves_the_grid_empty_and_the_rest_loaded(caplog):
    with caplog.at_level(logging.WARNING):
        found, = grids(load({'kind': 'probegrid', 'resolution': [3, 2, 2],
                             'irradiance': 'data:application/octet-stream;base64,AAAA'}).group)
    assert not found.filled and found.counts == (3, 2, 2)
    assert 'irradiance' in caplog.text


def test_data_made_for_other_counts_is_refused(caplog):
    with caplog.at_level(logging.WARNING):
        found, = grids(load({'kind': 'probegrid', 'resolution': [3, 2, 2], 'irradiance': uri((2, 2, 2))}).group)
    assert not found.filled


def test_a_file_name_with_no_document_beside_it_is_refused_not_read(caplog):
    with caplog.at_level(logging.WARNING):
        found, = grids(load({'kind': 'probegrid', 'irradiance': '/etc/passwd'}).group)
    assert not found.filled


def test_a_tag_on_a_material_is_not_read():
    assert probegridhooks.probegrid_hook(type('C', (), {'at': 'material'})()) is None
