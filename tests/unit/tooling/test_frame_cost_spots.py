"""What the shadow maps of spot lights cost a frame in which nothing they are drawn from has changed.

A spot light's map follows the casters inside its cone and radius. Which casters those are depends on the light and the
casters and on nothing else, so a still frame reads the answer made before and does the work of no caster.
"""
import numpy as np
import pytest

from OpenGLContext.passes.shadowplan import ReachState, ShadowPlanner
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.light import SpotLight
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scenes import drawn_image
from tests.helpers.frame_costs import counting as _counting
from OpenGLContext.passes import shadowplan


def _lit(geometry, colour):
    return basenodes.Shape(geometry=geometry, appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=colour)))


class _Hall:
    """Spheres in a row over a floor, lit by spot lights from above, each a node a test edits"""

    def __init__(self, casters=12, spots=2):
        self.spots = [SpotLight(location=(3.0 * n - 1.5 * spots, 5, 0), direction=(0, -1, 0), cutOffAngle=0.9, radius=14.0, shadows=True)
                      for n in range(spots)]
        self.balls = [basenodes.Transform(translation=(0.7 * x - 0.35 * casters, 0, -1), children=[
            _lit(basenodes.Sphere(radius=0.3), (0.8, 0.3, 0.2))]) for x in range(casters)]
        floor = basenodes.Transform(translation=(0, -1, 0), children=[_lit(basenodes.Box(size=(24, 0.2, 24)), (0.6, 0.6, 0.6))])
        self.nodes = [*self.spots, *self.balls, floor]


def _drawn(context):
    return drawn_image(context)


def _hall_context(scene_context, casters, spots):
    hall = _Hall(casters, spots)
    manager = scene_context(hall.nodes, size=(64, 64), ibl='off', shadows=True)
    return hall, manager


@pytest.mark.parametrize(('casters', 'spots'), [(6, 1), (24, 1), (24, 4)])
def test_a_still_frame_works_out_the_casters_of_no_cone(scene_context, monkeypatch, casters, spots):
    hall, manager = _hall_context(scene_context, casters, spots)
    entries = _counting(monkeypatch, ShadowPlanner, '_casterEntries')
    within = _counting(monkeypatch, ShadowPlanner, 'castersWithin')
    states = _counting(monkeypatch, ReachState, '__init__')
    fits = _counting(monkeypatch, ShadowPlanner, '_spotViewProjection')
    with manager as context:
        for _ in range(4):
            context.OnDraw(force=1)
        for call in (entries, within, states, fits):
            call.clear()
        context.OnDraw(force=1)
        assert not entries and not within and not states and not fits, (len(entries), len(within), len(states), len(fits))
        context.getViewPlatform().position = (1.0, 4, 14)
        context.OnDraw(force=1)
        # The casters in the camera's view have their points made again for the cascades' fit, once for the frame.
        assert len(entries) <= 1 and not within and not states and not fits, 'the cone does not follow the camera'
    assert len(hall.spots) == spots


def test_a_caster_that_moves_has_its_cones_worked_out_once_a_light_and_not_once_a_caster(scene_context, monkeypatch):
    hall, manager = _hall_context(scene_context, 24, 3)
    within = _counting(monkeypatch, ShadowPlanner, 'castersWithin')
    with manager as context:
        for _ in range(4):
            context.OnDraw(force=1)
        within.clear()
        hall.balls[5].translation = (0.5, 1.0, -1)
        context.OnDraw(force=1)
        assert len(within) == 3


def test_the_picture_follows_every_input_a_cone_is_worked_out_from(scene_context, monkeypatch):
    hall, manager = _hall_context(scene_context, 10, 2)
    with manager as context:
        for _ in range(3):
            context.OnDraw(force=1)

        def fresh():
            with monkeypatch.context() as patched:
                patched.setattr(shadowplan.ShadowPlanner, '_reach_held', property(lambda self: None, lambda self, value: None))
                patched.setattr(shadowplan.ShadowPlanner, 'depthMapFresh', lambda self, *args, **named: False)
                return _drawn(context)
        check_memo_inputs(lambda: _drawn(context), [
            ('a caster', lambda: setattr(hall.balls[3], 'translation', (-1.5, 2.0, -1))),
            ('the direction', lambda: setattr(hall.spots[0], 'direction', (0.4, -1, 0.1))),
            ('the place', lambda: setattr(hall.spots[1], 'location', (2.0, 4, 1))),
            ('the cone', lambda: setattr(hall.spots[0], 'cutOffAngle', 0.4)),
            ('the radius', lambda: setattr(hall.spots[1], 'radius', 5.0)),
            ('a caster scaled', lambda: setattr(hall.balls[7], 'scale', (3, 3, 3))),
        ], fresh=fresh, same=lambda a, b: bool(np.array_equal(a, b)))
