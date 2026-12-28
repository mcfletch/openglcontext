"""What more than one test module takes from ``tests/unit/editing/test_multiview_mixin.py``."""

from OpenGLContext.events.inputstate import InputState
from OpenGLContext.multiview.mixin import MultiViewMixin
from OpenGLContext.multiview.views import ViewLayout
from OpenGLContext.ui.metrics import FontMetrics
from OpenGLContext.ui.overlay import OverlayStackMixin


VIEWPORT = (800, 600)
LOW, HIGH = (-10.0, 0.0, -10.0), (10.0, 6.0, 10.0)


class World:
    """The rest of a context: what the mix-ins reach for, and nothing else."""

    def __init__(self):
        self.redraws = 0
        self.dispatched = []
        self.viewport = VIEWPORT
        self.cursors = []
        self.captureSuspended = None
        self.inputState = InputState()
        self.platform = object()

    def getViewPort(self):
        return self.viewport

    def getViewLayout(self):
        return ViewLayout.single()

    def getViewPlatform(self):
        return self.platform

    def triggerRedraw(self, force=0):  # noqa: ARG002 the signature of Context.triggerRedraw
        self.redraws += 1

    def hasMouseMoveHandlers(self):
        return False

    def setPointerShape(self, name):
        self.cursors.append(name)
        return True

    def suspendPointerCapture(self, suspend):
        self.captureSuspended = suspend

    def getInputState(self):
        return self.inputState

    def screenTrees(self, _metrics, now=None):  # noqa: ARG002 the signature of OverlayStackMixin.screenTrees
        return []

    def overlayMetrics(self):
        return FontMetrics(8, 16, 2)

    def ViewPort(self, width, height):
        self.viewport = (width, height)

    def ProcessEvent(self, event):
        self.dispatched.append(event)
        return event


class Window(OverlayStackMixin, MultiViewMixin, World):
    """The two mix-ins over a stand-in world, in the order they are used in."""
