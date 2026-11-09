"""What the offscreen main loop does between frames.

A loop that draws only its ``frameCount`` floor has no idle work to run. A loop
that something keeps going through ``wantsMoreFrames`` -- a viewer walking a
route, a capture waiting for a streamed world -- runs what a windowed loop runs
before each draw, because that work is how the world loads and streams.
"""
import types

import pytest

from OpenGLContext.windowsystem.egl import EGLWindowSystem
from OpenGLContext.windowsystem.wgl import WGLWindowSystem


class _Context:
    """The calls the loop makes of a context, in order"""

    def __init__(self, frame_count=1, driven_frames=0):
        self.frameCount = frame_count
        self.loopTrace = None
        self.calls = []
        self._driven = driven_frames

    def wantsMoreFrames(self):
        self._driven -= 1
        return self._driven >= 0

    def runRenderQueue(self):
        self.calls.append('queue')

    def pumpKeyRepeats(self):
        self.calls.append('repeats')

    def OnIdle(self):
        self.calls.append('idle')

    def runFrameHooks(self):
        self.calls.append('hooks')

    def OnDraw(self, force=0):
        self.calls.append('draw')

    def closeJournals(self, reason):
        self.calls.append('closed:' + reason)


@pytest.fixture(params=[EGLWindowSystem, WGLWindowSystem], ids=['egl', 'wgl'])
def loop(request, monkeypatch):
    def make(**named):
        context = _Context(**named)
        windowsystem = request.param(context)
        # What each loop's running() reads: EGL a display, WGL a window
        windowsystem.display = windowsystem.window = types.SimpleNamespace()
        monkeypatch.setattr(windowsystem, 'release', lambda: context.calls.append('released'))
        return windowsystem, context
    return make


def test_a_loop_with_only_its_floor_to_draw_runs_no_idle_work(loop):
    windowsystem, context = loop(frame_count=3)
    windowsystem.mainLoop()
    assert context.calls == ['draw'] * 3 + ['closed:mainloop-ended', 'released']


def test_a_loop_something_keeps_going_runs_the_idle_work_before_each_draw(loop):
    windowsystem, context = loop(frame_count=1, driven_frames=2)
    windowsystem.mainLoop()
    frame = ['queue', 'repeats', 'idle', 'hooks', 'draw']
    assert context.calls == frame + frame + ['closed:mainloop-ended', 'released']


def test_the_floor_is_drawn_whether_or_not_anything_drives_the_loop(loop):
    windowsystem, context = loop(frame_count=3, driven_frames=1)
    windowsystem.mainLoop()
    assert context.calls.count('draw') == 3
    assert context.calls.count('idle') == 1
