"""What the frames after a tile arrives ask again of the shapes it brought (GL, PBR core).

The first frame that draws a tile uploads its textures. Nothing a state is made from changes by that,
so no state is made twice.
"""
import numpy as np
import pytest
from PIL import Image

glfw = pytest.importorskip("glfw")

from OpenGLContext.passes import shapestate
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from tests.helpers.frame_costs import counting
from tests.helpers.glrender import base_env, frames_of

SIZE = (96, 72)


@pytest.fixture
def env(monkeypatch):
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0')
    return monkeypatch


def _tile(shapes=8, looks=2):
    """``shapes`` quads in a row, sharing ``looks`` textured appearances, in front of the camera"""
    appearances = [basenodes.Appearance(material=PhysicalMaterial(baseTexture=ImageDataTexture(
        image=Image.new('RGB', (4, 4), (200, 40 * at, 40))))) for at in range(looks)]
    quad = dict(positions=np.array([(0, 0, 0), (0.5, 0, 0), (0.5, 0.5, 0), (0, 0.5, 0)], 'f'),
                normals=np.array([(0, 0, 1)] * 4, 'f'), texcoords=np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f'),
                indices=np.array([0, 1, 2, 0, 2, 3], np.uint32))
    return [basenodes.Viewpoint(position=(0.0, 0.0, 6.0)),
            *[basenodes.Transform(translation=(at * 0.6 - 2.0, 0, 0), children=[basenodes.Shape(
                geometry=PBRMesh(**quad), appearance=appearances[at % looks])]) for at in range(shapes)]]


def test_the_frame_that_uploads_the_textures_of_a_tile_leaves_each_state_as_it_made_it(render_scene, env, monkeypatch):
    made = counting(monkeypatch, shapestate.ShapeState, '__init__')
    frames_of(render_scene, _tile(shapes=8, looks=2), frames=5, size=SIZE)
    assert len(made) == 8


def test_the_frame_that_uploads_the_textures_of_a_tile_makes_each_look_once(render_scene, env, monkeypatch):
    made = counting(monkeypatch, shapestate.Look, '__init__')
    frames_of(render_scene, _tile(shapes=8, looks=2), frames=5, size=SIZE)
    assert len(made) == 2
