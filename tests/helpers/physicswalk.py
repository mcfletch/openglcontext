"""What more than one test module takes from ``tests/unit/physics/test_physicswalk.py``."""

import numpy as np

from OpenGLContext import quaternion
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.move.navigationdefinition import Navigation
from OpenGLContext.move.physicswalk import PhysicsWalkMixin
from OpenGLContext.move.viewplatform import ViewPlatform
from OpenGLContext.physics.service import Physics
from OpenGLContext.physics.settings import PhysicsDefinition
from OpenGLContext.scenegraph import basenodes


#: The physics services the hosts of a test made, closed after it.
SERVICES = []


def close_services():
    """Close the services ``_service`` made, and stop holding them."""
    while SERVICES:
        SERVICES.pop().close()


def _service():
    """A physics service stepped in the frame, as a capture's is."""
    made = Physics(PhysicsDefinition(mode='inline'))
    SERVICES.append(made)
    return made


def quad(size=20.0, y=0.0):
    """A ``size`` x ``size`` floor quad centred on the origin at height ``y``."""
    h = size / 2.0
    return basenodes.Shape(geometry=basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[
            (-h, y, -h), (h, y, -h), (h, y, h), (-h, y, h)]),
        coordIndex=[0, 1, 2, 3, -1]))


class Manager:
    """Stands in for the free-fly movement manager, recording bind/unbind."""

    def __init__(self):
        self.bound = True

    def bind(self, _context):
        self.bound = True

    def unbind(self, _context):
        self.bound = False


class Platform:
    """A view platform the avatar can be seated at and read back from."""

    def __init__(self, position=(0.0, 0.0, 0.0)):
        self.position = np.array(tuple(position) + (1.0,), dtype='d')
        self.quaternion = quaternion.fromXYZR(0, 1, 0, 0)

    def setPosition(self, position):
        self.position = np.array(tuple(position) + (1.0,), dtype='d')

    def setOrientation(self, orientation):
        x, y, z, r = orientation
        self.quaternion = quaternion.fromXYZR(x, y, z, r)

    forward = ViewPlatform.forward


def Definition():
    """A definition with no modes that move a body yet, as a viewer starts."""
    return ContextDefinition(navigation=Navigation(modes=['examine']))


class Host(PhysicsWalkMixin):
    """A context that has never heard of glTF, with walking mixed in."""

    def __init__(self, scene=None):
        self.sg = scene
        self.physics = _service()
        self.platform = Platform()
        self.movementManager = Manager()
        self.contextDefinition = Definition()
        self.handlers = []
        self.redraws = 0
        self.modeChanges = 0

    def getViewPlatform(self):
        return self.platform

    def addEventHandler(self, kind, name=None, function=None, **named):
        self.handlers.append((kind, name, named.get('state'), function))

    def triggerRedraw(self, count):
        self.redraws += count

    def getNavigation(self):
        return None

    def updateNavigation(self, dt):
        pass

    def onPhysicsModeChanged(self):
        super().onPhysicsModeChanged()
        self.modeChanges += 1
