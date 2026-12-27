"""A click is answered on desktop GL with a screen-space lighting option on and no temporal anti-aliasing."""
import pytest

from OpenGLContext.events.mouseevents import MouseButtonEvent
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.rendersettings import merged

SIZE = 96


def click_hits(**definition):
    """The object paths a click on a sphere reaches its handler with, a list for each call of the handler."""
    sphere = basenodes.Shape(geometry=basenodes.Sphere(radius=2),
                             appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.8, 0.8))))
    with scene_context([basenodes.Transform(children=[basenodes.TouchSensor(), sphere])],
                       size=(SIZE, SIZE), **merged({'quality': {'temporalAA': 'off'}}, definition)) as context:
        hits = []

        def clicked(event):     # handlers are held weakly: this name keeps it for the click
            hits.append(event.getObjectPaths())

        context.addEventHandler('mousebutton', button=0, state=1, function=clicked)
        drawn_image(context)
        width, height = context.getViewPort()
        event = MouseButtonEvent()
        event.button, event.state, event.modifiers = 0, 1, (0, 0, 0)
        event.pickPoint = (width // 2, height // 2)
        context.addPickEvent(event)
        context.triggerPick()
        drawn_image(context)
        context.flushPendingPicks()
    return hits


@pytest.mark.parametrize('definition', [
    {}, {'occlusion': {'method': 'screen'}}, {'reflections': {'method': 'screen'}}, {'gi': {'method': 'screen'}},
], ids=['none', 'ambient occlusion', 'reflections', 'bounce light'])
def test_a_click_on_a_shape_runs_its_handler(definition):
    hits = click_hits(**definition)
    assert hits and hits[0] and hits[0][0]
