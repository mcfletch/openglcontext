"""Nodes made by a thread that no scene holds yet change nothing the passes count.

A tile parsed on a loader thread makes hundreds of nodes, each of which says it got children, a geometry and an appearance.
The Vulkan pass walks its scene again at a new child and looks for the mirrors again at a new appearance, so inside
:func:`OpenGLContext.scenegraph.unattached.building` those messages are not counted.  None of it needs a device.
"""
import threading

import pytest

from OpenGLContext.loaders.tiles3d import gltf_uploader
from OpenGLContext.loaders.tiles3d.sample import build_sample_tileset
from OpenGLContext.loaders.tiles3d.tileset import build_runtime_tileset
from OpenGLContext.passes import reflection
from OpenGLContext.passes.device import framescene
from OpenGLContext.scenegraph import basenodes, lod, unattached


def _counts(walk, nodes):
    """What counts a change of the scene: the walk's structure, the sets of the fields it follows, the mirrors and the levels."""
    walk.walked(nodes)
    return walk.generation, walk._watch.sets, reflection.mirror_generation(), lod.level_generation()


def _model():
    """What a parsed model sends: children, a geometry, an appearance, a level's range."""
    shape = basenodes.Shape()
    shape.geometry = basenodes.Box()
    shape.appearance = basenodes.Appearance(material=basenodes.Material())
    group = basenodes.Transform()
    group.children.append(shape)
    levels = lod.LOD(level=[group], range=[10.0])
    levels.range = [20.0]
    return levels


@pytest.fixture
def scene():
    """A walk of a scene with a shape and a light, made once."""
    nodes = [basenodes.Transform(children=[basenodes.Shape(geometry=basenodes.Box())]), basenodes.PointLight()]
    walk = framescene.SceneWalk()
    walk.walked(nodes)
    return walk, nodes


def test_a_model_made_in_the_block_moves_no_count(scene):
    walk, nodes = scene
    before = _counts(walk, nodes)
    with unattached.building():
        _model()
    assert _counts(walk, nodes) == before


def test_a_model_made_outside_it_moves_them(scene):
    walk, nodes = scene
    before = _counts(walk, nodes)
    _model()
    after = _counts(walk, nodes)
    assert all(now != then for now, then in zip(after, before, strict=True))


def test_a_block_inside_a_block_leaves_the_outer_one_in_force(scene):
    walk, nodes = scene
    before = _counts(walk, nodes)
    with unattached.building():
        with unattached.building():
            pass
        _model()
    assert _counts(walk, nodes) == before


def test_the_block_is_left_by_an_error(scene):
    with pytest.raises(RuntimeError), unattached.building():
        raise RuntimeError('the parse failed')
    assert not unattached.is_building()


def test_what_another_thread_changes_meanwhile_is_counted(scene):
    walk, nodes = scene
    before = walk.walked(nodes), walk.generation
    inside, done = threading.Event(), threading.Event()

    def parse():
        with unattached.building():
            inside.set()
            done.wait(10)

    thread = threading.Thread(target=parse)
    thread.start()
    try:
        assert inside.wait(10)
        added = basenodes.Shape(geometry=basenodes.Sphere())
        nodes[0].children.append(added)
        assert added in [node for node, _path in walk.walked(nodes).shapes]
        assert walk.generation != before[1]
    finally:
        done.set()
        thread.join(10)


def test_the_tile_loader_parses_in_the_block(tmp_path, scene):
    walk, nodes = scene
    path = build_sample_tileset(str(tmp_path))
    import json
    with open(path) as handle:
        document = json.load(handle)
    tile = build_runtime_tileset(document, base_uri=str(tmp_path) + '/').root
    before = _counts(walk, nodes)
    gltf_uploader.make_tile_loader()(tile)
    assert _counts(walk, nodes) == before
