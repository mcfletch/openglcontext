"""The sort keys of the shapes whose key is made from their fields and the view.

A blended shape's key holds the window depth of the shape's origin, which is worked out from its
world matrix and the projection. Neither moves with the camera, so a camera that moves every frame
reads the keys the walk holds for the paths it has not changed and asks no shape for its key.
"""
import pytest

from OpenGLContext.passes import _flat
from OpenGLContext.scenegraph import basenodes, shape
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.memo import check_memo_inputs
from tests.helpers.frame_costs import counting as _counting


def _glass(x, transparency=0.5):
    return basenodes.Transform(translation=(x, 0, -3 - x * 0.2), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(0.8, 0.8, 0.8)), appearance=basenodes.Appearance(
            material=PhysicalMaterial(baseColor=(0.2, 0.4, 0.9), transparency=transparency)))])


def _label(x):
    return basenodes.Transform(translation=(x, 1, -2), children=[basenodes.Shape(
        geometry=basenodes.Text(string=['label %d' % x], fontStyle=basenodes.FontStyle(size=0.4)),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(1, 1, 1))))])


class _Scene:
    def __init__(self):
        self.glass = [_glass(x) for x in (-1.5, -0.5, 0.5, 1.5)]
        self.labels = [_label(x) for x in (-1, 0, 1)]
        floor = basenodes.Transform(translation=(0, -1, -3), children=[basenodes.Shape(
            geometry=basenodes.Box(size=(8, 0.2, 8)), appearance=basenodes.Appearance(
                material=PhysicalMaterial(baseColor=(0.6, 0.6, 0.6))))])
        self.nodes = [basenodes.DirectionalLight(direction=(-1, -1, -1)), floor,
                      *self.glass, *self.labels]


@pytest.fixture
def seen(scene_context, monkeypatch):
    """The scene, its context, and the record sets the passes make, newest last"""
    scene = _Scene()
    made = []
    real = _flat.FlatPass.renderSet

    def recording(self, *args, **named):
        records = real(self, *args, **named)
        made.append((self, records))
        return records
    monkeypatch.setattr(_flat.FlatPass, 'renderSet', recording)
    with scene_context(scene.nodes, size=(96, 96), ibl='off', shadows=False) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        yield scene, context, made


def _keys(context, made):
    context.OnDraw(force=1)
    return [record[0] for record in made[-1][1]]


def _fresh(made):
    owner, records = made[-1]
    return [record[5].sortKey(owner, record[2]) for record in records]


def test_a_moving_camera_asks_no_shape_for_its_key(seen, monkeypatch):
    scene, context, made = seen
    asked = _counting(monkeypatch, shape.Shape, 'sortKey')
    x = 0.0
    for _ in range(4):
        x += 0.2
        context.getViewPlatform().position = (x, 0, 4)
        context.OnDraw(force=1)
    assert not asked


def test_the_keys_are_those_each_shape_answers_after_every_edit(seen):
    scene, context, made = seen
    assert any(key[0] for key in _keys(context, made)), 'the scene has blended shapes'
    check_memo_inputs(lambda: _keys(context, made), [
        ('the projection', lambda: context.getViewPlatform().setFrustum(1.2, 1.0, 0.1, 100.0)),
        ('a shape moved', lambda: setattr(scene.glass[1], 'translation', (-0.5, 0.5, -6))),
        ('a label moved', lambda: setattr(scene.labels[2], 'translation', (1, 1, -5))),
        ('a transparency', lambda: setattr(
            scene.glass[0].children[0].appearance.material, 'transparency', 0.0)),
    ], fresh=lambda: _fresh(made), same=lambda a, b: a == b)


def test_the_camera_moving_leaves_the_keys_as_they_are(seen):
    scene, context, made = seen
    before = _keys(context, made)
    context.getViewPlatform().position = (0.7, 0.2, 4.5)
    assert _keys(context, made) == before == _fresh(made)
