"""What a frame asks of a subtree is made from a loader thread, and the first frame finds it held.

None of it needs GL: the walk of the scene is the frame's first reader.
"""
import threading

import numpy as np
from PIL import Image
from vrml.vrml97 import transformmatrix

from OpenGLContext import frustum
from OpenGLContext.passes import priming, shapestate
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.passes import shaderfeatures
from OpenGLContext.passes.shaderfeatures import shape_needs
from OpenGLContext.scenegraph import basenodes, boundingvolume
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from tests.helpers.frame_costs import counting as _counting


def _tile(shapes=20, looks=4):
    """``shapes`` meshes, each in a transform of its own, sharing ``looks`` appearances"""
    appearances = [basenodes.Appearance(material=PhysicalMaterial(baseTexture=ImageDataTexture(
        image=Image.new('RGB', (2, 2))))) for _ in range(looks)]
    kids = []
    for at in range(shapes):
        mesh = PBRMesh(positions=np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], 'f'),
                       normals=np.array([[0, 0, 1]] * 3, 'f'), indices=np.array([0, 1, 2], 'I'))
        mesh.boundingVolume()
        kids.append(basenodes.Transform(translation=(at * 3.0, 0, 0), children=[
            basenodes.Shape(geometry=mesh, appearance=appearances[at % looks])]))
    return basenodes.Group(children=kids)


def _walk(tile):
    passing = FlatPass(basenodes.sceneGraph(children=[tile]), [])
    passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))
    return passing._walkPaths()  # noqa: SLF001 the walk is the frame's first reader


def test_prime_answers_how_many_shapes_it_made_ready():
    assert priming.prime(_tile(shapes=12)) == 12


def test_a_walk_of_a_primed_tile_makes_no_state_no_volume_and_no_local_matrix(monkeypatch):
    tile = _tile()
    priming.prime(tile)
    states = _counting(monkeypatch, shapestate.ShapeState, '__init__')
    looks = _counting(monkeypatch, shapestate.Look, '__init__')
    volumes = _counting(monkeypatch, boundingvolume, 'cacheVolume')
    matrices = _counting(monkeypatch, transformmatrix, 'localMatrices')
    _walk(tile)
    assert (len(states), len(looks), len(volumes), len(matrices)) == (0, 0, 0, 0)
    _walk(_tile())
    assert len(matrices) == 20


def test_the_needs_of_a_primed_shape_are_held_for_the_frame_that_draws_it(monkeypatch):
    tile = _tile(shapes=8)
    priming.prime(tile)
    made = _counting(monkeypatch, shaderfeatures, '_compute_shape_needs')
    for each in tile.children:
        shape_needs(each.children[0])
    assert not made


def test_a_walk_of_an_unprimed_tile_makes_a_state_for_each_shape(monkeypatch):
    states = _counting(monkeypatch, shapestate.ShapeState, '__init__')
    _walk(_tile(shapes=9))
    assert len(states) == 9


def test_a_field_set_after_priming_is_read_by_the_walk():
    tile = _tile(shapes=6, looks=2)
    priming.prime(tile)
    shape = tile.children[0].children[0]
    first = shapestate.state_of(shape)
    assert not first.transmissive
    shape.appearance.material.transmission = 0.5
    assert shapestate.state_of(shape).transmissive
    assert shape_needs(shape) >= {'transmission'}


def test_a_tile_primed_on_another_thread_is_held_for_the_thread_that_walks_it(monkeypatch):
    tile = _tile()
    thread = threading.Thread(target=priming.prime, args=(tile,))
    thread.start()
    thread.join()
    states = _counting(monkeypatch, shapestate.ShapeState, '__init__')
    _walk(tile)
    assert not states


def test_a_node_that_is_no_shape_and_no_transform_is_left_alone():
    group = basenodes.Group(children=[basenodes.Group(children=[])])
    assert priming.prime(group) == 0
