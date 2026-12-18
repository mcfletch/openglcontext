"""What a frame costs for the content a zone hides from its camera.

The scene is a row of spheres that is always drawn, and an attic (a few spheres
and a level of detail) that a zone around the starting camera hides.
"""
import pytest

from OpenGLContext.passes import _flat, levelchoice
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.lod import LOD
from OpenGLContext.scenegraph.zone import Zone, ZoneVisibility

INSIDE, OUTSIDE = 0.0, 5.0


def _ball(x, y, z=-8.0):
    shape = basenodes.Shape(geometry=basenodes.Sphere(radius=0.3), appearance=basenodes.Appearance(material=basenodes.Material()))
    return basenodes.Transform(translation=(x, y, z), children=[shape]), shape


class _Scene:
    def __init__(self):
        row = [_ball(x, -1.0) for x in range(-2, 3)]
        attic = [_ball(x, 1.0) for x in range(-2, 3)]
        near, far = _ball(0, 0, 0), _ball(0, 0, 0)
        self.lod = LOD(level=[near[0], far[0]], range=[3.0])
        self.attic = basenodes.Transform(children=[
            *[holder for holder, _ in attic], basenodes.Transform(translation=(0, 2, -8), children=[self.lod])])
        zone = basenodes.Transform(translation=(INSIDE, 0, 4), children=[
            Zone(size=(3, 3, 3), settings=[ZoneVisibility(nodes=[self.attic], visible=False)])])
        self.children = [*[holder for holder, _ in row], self.attic, zone]
        self.row_shapes = {shape for _, shape in row}
        self.attic_shapes = {shape for _, shape in attic}
        self.records = []
        self.levelled = []

    def look_from(self, x):
        self.context.getViewPlatform().position = (x, 0.0, 4.0)
        self.context.OnDraw(force=1)
        return {record[5] for record in self.records[-1]}


@pytest.fixture
def scene(scene_context, monkeypatch):
    made = _Scene()
    render_set, choose = _flat.FlatPass.renderSet, levelchoice.LevelChoice.choose

    def recording(self, *args, **named):
        records = render_set(self, *args, **named)
        made.records.append(records)
        return records

    def choosing(self, paths, viewers, generation):
        made.levelled.append([path[-1] for path in paths])
        return choose(self, paths, viewers, generation)

    monkeypatch.setattr(_flat.FlatPass, 'renderSet', recording)
    monkeypatch.setattr(levelchoice.LevelChoice, 'choose', choosing)
    with scene_context(made.children, size=(96, 96), ibl='off', shadows=False) as context:
        made.context = context
        made.look_from(INSIDE)
        made.look_from(INSIDE)
        yield made


def test_the_zone_decides_what_is_drawn_each_time_the_camera_crosses_it(scene):
    for _ in range(2):
        inside = scene.look_from(INSIDE)
        assert scene.row_shapes <= inside and not (scene.attic_shapes & inside)
        outside = scene.look_from(OUTSIDE)
        assert scene.attic_shapes & outside


def test_a_still_view_reuses_its_records_while_a_zone_hides_something(scene):
    scene.look_from(INSIDE)
    first = scene.records[-1]
    scene.look_from(INSIDE)
    assert scene.records[-1] is first


def test_a_hidden_level_of_detail_chooses_no_level(scene):
    scene.look_from(INSIDE)
    assert all(scene.lod not in asked for asked in scene.levelled[-1:])
    scene.look_from(OUTSIDE)
    assert scene.lod in scene.levelled[-1]
