"""The PBR pass's per-shape batching answers follow every input they are made from.

``PBRPass.batchers`` remembers, per shape, the key an instance grouping puts it
under and whether it can be drawn instanced at all, so a frame does not work
either out again for a shape nothing has touched. Each test here asks, edits
one input in place, and asks again.
"""
import gc

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.passes.pbrpass import PBRPass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.reflector import PlanarReflector
from OpenGLContext.scenegraph.water.surface import WaterStyle


def _mesh():
    return PBRMesh(
        positions=np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0)], 'f'),
        normals=np.array([(0, 0, 1)] * 3, 'f'),
        texcoords=np.array([(0, 0), (1, 0), (1, 1)], 'f'),
        indices=np.array([0, 1, 2], np.uint32))


def _shape(material=None, geometry=None):
    return basenodes.Shape(
        geometry=geometry if geometry is not None else _mesh(),
        appearance=basenodes.Appearance(material=material or PhysicalMaterial()))


@pytest.fixture
def ask(monkeypatch):
    """Ask a pass for a shape's ``(key, instanceable)``, one grouping at a time."""
    monkeypatch.delenv('OPENGLCONTEXT_INSTANCE_COLLAPSE', raising=False)
    passing = PBRPass.__new__(PBRPass)

    def answer(shape):
        key, instanceable = passing.batchers()
        return key(shape), instanceable(shape)
    return answer


def test_an_untouched_shape_is_answered_from_the_memo(ask, monkeypatch):
    shape = _shape()
    first = ask(shape)
    monkeypatch.setattr(PBRPass, '_keyFor', lambda *_args: pytest.fail('asked again'))
    assert ask(shape) == first


def test_a_shape_that_becomes_a_mirror_is_drawn_singly(ask):
    shape = _shape()
    assert ask(shape)[1] is True
    shape.appearance.material.reflector = PlanarReflector()
    assert ask(shape)[1] is False


def test_a_mirror_switched_off_batches_again(ask):
    reflector = PlanarReflector()
    shape = _shape(PhysicalMaterial(reflector=reflector))
    assert ask(shape)[1] is False
    reflector.enabled = False
    assert ask(shape)[1] is True


def test_geometry_that_becomes_water_is_drawn_singly(ask):
    shape = _shape()
    assert ask(shape)[1] is True
    shape.geometry.waveStyle = WaterStyle()
    assert ask(shape)[1] is False


def test_a_texture_set_in_place_changes_the_key(ask):
    material = PhysicalMaterial()
    shape = _shape(material)
    before = ask(shape)[0]
    material.baseTexture = ImageDataTexture(image=Image.new('RGB', (2, 2)))
    assert ask(shape)[0] != before


def test_a_texture_removed_in_place_changes_the_key(ask):
    material = PhysicalMaterial(baseTexture=ImageDataTexture(image=Image.new('RGB', (2, 2))))
    shape = _shape(material)
    before = ask(shape)[0]
    material.baseTexture = None
    assert ask(shape)[0] != before


def test_an_impostor_does_not_batch_with_a_plain_material(ask):
    plain, impostor = _shape(), _shape()
    assert ask(plain)[0][1:] == ask(impostor)[0][1:]
    impostor.appearance.material.octahedralViews = 8
    assert ask(plain)[0][1:] != ask(impostor)[0][1:]


def test_a_new_appearance_is_seen(ask):
    shape = _shape()
    ask(shape)
    shape.appearance = basenodes.Appearance(material=PhysicalMaterial(
        reflector=PlanarReflector()))
    assert ask(shape)[1] is False


def test_a_shape_that_has_gone_leaves_nothing_behind(monkeypatch):
    """The answer is kept on the shape's holder in vrml's cache, and a collected shape's goes with it.

    A collected shape's address is handed to the next object of its size, so
    a memo keyed on addresses would answer a new shape with the old one's key.
    """
    from vrml import cache
    monkeypatch.delenv('OPENGLCONTEXT_INSTANCE_COLLAPSE', raising=False)
    passing = PBRPass.__new__(PBRPass)
    key, _instanceable = passing.batchers()
    shape = _shape()
    key(shape)
    held = id(shape)
    assert held in cache.CACHE
    del shape
    gc.collect()
    assert held not in cache.CACHE


class TestWhatOneGroupingAsksOnce:
    """An instance grouping asks a shape for its key and then whether it can be drawn
    instanced; the work of the first answers the second."""

    def _counted(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_INSTANCE_COLLAPSE', raising=False)
        asked = []
        real = PBRPass._keyFor
        monkeypatch.setattr(PBRPass, '_keyFor', lambda self, shape, collapse: asked.append(1) or real(self, shape, collapse))
        return asked

    def test_a_shape_asked_for_its_key_and_then_its_flag_is_worked_out_once(self, monkeypatch):
        asked = self._counted(monkeypatch)
        key, instanceable = PBRPass.__new__(PBRPass).batchers()
        shape = _shape()
        key(shape)
        instanceable(shape)
        assert len(asked) == 1

    def test_each_shape_is_worked_out_in_its_turn(self, monkeypatch):
        asked = self._counted(monkeypatch)
        key, instanceable = PBRPass.__new__(PBRPass).batchers()
        shapes = [_shape() for _ in range(3)]
        for shape in shapes:
            key(shape)
            instanceable(shape)
        assert len(asked) == 3

    def test_the_answers_are_the_same_either_way(self, monkeypatch):
        self._counted(monkeypatch)
        shape = _shape()
        key, instanceable = PBRPass.__new__(PBRPass).batchers()
        together = (key(shape), instanceable(shape))
        apart = (PBRPass.__new__(PBRPass).batchers()[0](shape),
                 PBRPass.__new__(PBRPass).batchers()[1](shape))
        assert together == apart
