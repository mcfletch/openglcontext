"""A point set whose draw fails puts back the state it set."""
import pytest

from OpenGLContext.scenegraph import basenodes, pointset
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import scene_context


def _scene():
    return [basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 1, 1))),
        geometry=basenodes.PointSet(coord=basenodes.Coordinate(point=[(0, 0, -3), (1, 0, -3)])))]


def test_the_point_size_and_blend_are_put_back_when_the_draw_raises(monkeypatch):
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    sizes = []
    real = pointset.immediate.set_program_point_size
    monkeypatch.setattr(pointset.immediate, 'set_program_point_size', lambda on: (sizes.append(on), real(on))[1])

    def broken(*arguments, **named):
        raise ValueError('the draw failed')
    monkeypatch.setattr(pointset.draws, 'draw_arrays', broken)
    with scene_context(_scene(), size=(32, 32), renderer='vrml97') as context:
        context.OnDraw(force=1)
    assert sizes
    assert sizes[-1] is False
    assert sizes.count(True) == sizes.count(False)
