"""Picking a scene on desktop GL and on WebGPU, for the parity tests of the nodes a pick reaches.

:func:`picked` clicks each point of a list in turn and answers which of the scene's nodes the pointer event found and the window depth
under it, so the two APIs' answers can be compared.
"""
from OpenGLContext.events.mouseevents import MouseButtonEvent
from OpenGLContext.testing.scenes import scene_context

SIZE = (96, 96)
#: The points of a grid across the middle of the window, away from its edge.
POINTS = [(x, y) for y in (30, 40, 48, 56, 66) for x in (30, 40, 48, 56, 66)]


def nodes_of(children):
    """Every node of ``children`` and of their ``children`` and ``geometry``, in order: what an index in :func:`picked`'s answer counts among."""
    found = []

    def collect(nodes):
        for node in nodes:
            found.append(node)
            geometry = getattr(node, 'geometry', None)
            if geometry:
                found.append(geometry)
            collect(getattr(node, 'children', None) or [])

    collect(children)
    return found


def picked(api, children, points=POINTS, size=SIZE, **definition):
    """For each point, ``(index among nodes_of(children) of the node picked or None, the window depth)``."""
    everything = nodes_of(children)
    found = {}

    def hit(event):
        paths = event.getObjectPaths()
        node = paths[0][-1] if paths and paths[0] else None
        found[tuple(int(v) for v in event.getPickPoint())] = (
            None if node is None else next(i for i, each in enumerate(everything) if each is node), float(event.viewCoordinate[2]))

    with scene_context(children, size=size, api=api, **{'ibl': 'off', **definition}) as context:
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
