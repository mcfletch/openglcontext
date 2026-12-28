"""A pointer resting on a MouseOver is in it once, and not out and in again as the choice switches.

The MouseOver switches its choice when the pointer enters, which drops the path
of the choice that was under the pointer and adds the path of the other.  The
pick that reads the id buffer drawn before the switch must still find the path
it drew, or the pointer reads as on nothing and the node is told it left.
"""
import pytest

from OpenGLContext.events.mouseevents import MouseMoveEvent
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.mouseover import MouseOver
from OpenGLContext.testing.scenes import scene_context

FRAMES = 14


def sphere(colour):
    return basenodes.Shape(
        geometry=basenodes.Sphere(radius=0.5),
        appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=colour)))


@pytest.mark.parametrize('asynchronous', [False, True])
def test_the_pointer_enters_once_and_does_not_leave(gl_context, monkeypatch, asynchronous):
    seen = []
    enter, leave = MouseOver.OnMouseIn, MouseOver.OnMouseOut
    monkeypatch.setattr(MouseOver, 'OnMouseIn', lambda self, event: (seen.append('in'), enter(self, event)))
    monkeypatch.setattr(MouseOver, 'OnMouseOut', lambda self, event: (seen.append('out'), leave(self, event)))
    over = MouseOver(whichChoice=0, choice=[sphere((0, 0, 1)), sphere((0, 1, 0))])
    with scene_context([over], size=(96, 96), pickAsync=asynchronous) as context:
        context.OnDraw(force=1)
        for _ in range(FRAMES):
            move = MouseMoveEvent()
            move.buttons, move.modifiers, move.pickPoint = (), (0, 0, 0), (48, 48)
            context.addPickEvent(move)
            context.triggerPick()
            context.OnDraw(force=1)
        context.flushPendingPicks()
        context.OnDraw(force=1)
    assert seen == ['in']
    assert over.whichChoice == 1
