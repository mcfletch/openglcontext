"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_pick.py``."""

from OpenGLContext.events.mouseevents import MouseButtonEvent
from OpenGLContext.testing.scenes import scene_context
from tests.helpers import scenes


SIZE = (96, 96)

POINTS = [(x, y) for y in (10, 34, 48, 62, 86) for x in (10, 34, 48, 62, 86)]


def picked(api, children, points=POINTS, **definition):
    """For each point, the index among the scene's shapes of the one picked (None for none), the depth, and the event."""
    shapes = scenes.shapes_of(children)
    found = {}

    def hit(event):
        paths = event.getObjectPaths()
        node = paths[0][-1] if paths and paths[0] else None
        index = None if node is None else next(i for i, shape in enumerate(shapes) if shape is node)
        found[tuple(int(v) for v in event.getPickPoint())] = (index, float(event.viewCoordinate[2]), event)

    definition = {'ibl': 'off', 'shadowCascades': 2, 'transmission': 'full', **definition}
    with scene_context(children, size=SIZE, api=api, **definition) as context:
        context.addEventHandler('mousebutton', button=0, state=1, function=hit)
        context.OnDraw(force=1)
        for x, y in points:
            # One click a frame: events of one kind in one frame are the same news twice, and only the last is answered
            event = MouseButtonEvent()
            event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (x, y)
            context.addPickEvent(event)
            context.OnDraw(force=1)
            context.flushPendingPicks()
    return found
