"""What text and other blended shapes cost a frame in which the camera moves.

The blended shapes of a frame draw from the matrices of one :class:`DrawRecords` made for the run, as the
opaque shapes do, and a text's size on screen is read from the same records: one product for every row.
"""
import numpy as np
import pytest

from OpenGLContext.capture import read_back_buffer
from OpenGLContext.passes import drawrecords, shaderpass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.text import pillowtext
from tests.unit.frame_costs import counting as _counting


def _label(x, y):
    return basenodes.Transform(translation=(x, y, -2), children=[basenodes.Shape(
        geometry=basenodes.Text(string=['label', 'second'], fontStyle=basenodes.FontStyle(size=0.4)),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(1, 1, 1))))])


def _glass(x):
    return basenodes.Transform(translation=(x, -0.5, -3), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(0.8, 0.8, 0.8)), appearance=basenodes.Appearance(
            material=PhysicalMaterial(baseColor=(0.2, 0.4, 0.9), transparency=0.5)))])


def _scene():
    return [basenodes.DirectionalLight(direction=(-1, -1, -1)), *(_label(x, 0.8) for x in (-1.5, 0, 1.5)),
            *(_glass(x) for x in (-1, 1))]


class _Walk:
    def __init__(self, context):
        self.context = context
        self.platform = context.getViewPlatform()
        self.x = 0.0
        for _ in range(3):
            self.frame()

    def frame(self):
        self.x += 0.05
        self.platform.position = (self.x, 0, 4)
        self.context.OnDraw(force=1)
        return read_back_buffer(context=self.context)[0]


@pytest.fixture
def walk(scene_context):
    with scene_context(_scene(), size=(96, 96), ibl='off', shadows=False) as context:
        yield _Walk(context)


def test_a_texts_size_on_screen_is_one_product_for_the_frame(walk, monkeypatch):
    single = _counting(monkeypatch, pillowtext, 'pixels_per_unit')
    stacked = _counting(monkeypatch, pillowtext, 'pixels_per_unit_stack')
    walk.frame()
    assert not single and len(stacked) == 1


def test_the_blended_shapes_read_their_normal_matrices_from_the_records(walk, monkeypatch):
    solved = _counting(monkeypatch, shaderpass, 'normal_matrix')
    made = _counting(monkeypatch, drawrecords.DrawRecords, '__init__')
    walk.frame()
    assert not solved
    assert len(made) >= 2        # the opaque run's, and the blended run's


def test_the_picture_is_the_one_each_draw_solved_alone_makes(walk, monkeypatch):
    def at(x):
        walk.platform.position = (x, 0.2, 4)
        walk.context.OnDraw(force=1)
        return read_back_buffer(context=walk.context)[0]
    places = (0.0, 0.4, -0.7)
    kept = [at(x) for x in places]
    with monkeypatch.context() as patched:
        patched.setattr(drawrecords.DrawRecords, 'row_of', lambda self, matrix: None)
        alone = [at(x) for x in places]
    assert kept[0].std() > 5
    for first, second in zip(kept, alone):
        assert np.array_equal(first, second)
