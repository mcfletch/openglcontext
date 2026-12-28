"""What more than one test module takes from ``tests/unit/physics/test_physics_tutorials.py``."""

import contextlib
import importlib.util
import os
import sys
import time
from pathlib import Path

from OpenGLContext import renderoptions
from OpenGLContext.video.clock import FixedStepClock


TUTORIALS = Path(__file__).resolve().parents[1] / 'tutorials'
FRAME = 1.0 / 60.0


#: Seconds after which a run waiting for a world on its own thread to do something gives up.
PATIENCE = 120.0


def load(directory, name):
    """The tutorial ``name`` of ``directory`` as a module, its siblings importable."""
    folder = str(TUTORIALS / directory)
    path = TUTORIALS / directory / (name + '.py')
    if not path.exists():
        raise FileNotFoundError(path)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, folder)
    try:
        sys.modules[name] = module
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(folder)
    return module


class Run:
    """A tutorial's context, and the frames it is given."""

    def __init__(self, context, clock, module):
        self.context = context
        self.clock = clock
        self.module = module

    @property
    def physics(self):
        return self.context.physics

    def frame(self):
        self.clock.advance()
        self.context.runRenderQueue()
        self.context.OnIdle()
        self.context.runFrameHooks()
        self.context.OnDraw(force=1)

    def seconds(self, seconds):
        for _ in range(int(round(seconds / FRAME))):
            self.frame()

    def until(self, condition, seconds=20.0):
        """Draw frames until ``condition()`` holds; whether it did within ``seconds`` of world time."""
        for _ in range(int(round(seconds / FRAME))):
            if condition():
                return True
            self.frame()
        return condition()

    def wait_for(self, condition, fps=60.0, patience=PATIENCE):
        """Draw a frame every ``1/fps`` seconds of real time until ``condition()`` holds.

        A world on a thread of its own advances in wall-clock time whatever its
        frames take, so what it has done by a given frame depends on how long
        the frames before it were, the first one's shader compile among them.
        The run ends when the condition holds, and ``patience`` seconds is the
        time after which a run that cannot reach it gives up. Returns whether
        the condition held.
        """
        frame = 1.0 / fps
        ends = time.monotonic() + patience
        while not condition():
            if time.monotonic() >= ends:
                return False
            started = time.monotonic()
            self.frame()
            time.sleep(max(0.0, frame - (time.monotonic() - started)))
        return True


@contextlib.contextmanager
def running(directory, name, mode='inline', environment=None):
    """The ``TestContext`` of a tutorial, made and drawn in a hidden window."""
    settings = {'OPENGLCONTEXT_PHYSICS_MODE': mode, 'OPENGLCONTEXT_AUDIO': '0',
                'OPENGLCONTEXT_DISABLE_FPS_DISPLAY': '1', **(environment or {})}
    saved = {key: os.environ.get(key) for key in settings}
    os.environ.update(settings)
    renderoptions.reset_env_cache()
    module = load(directory, name)
    try:
        with FixedStepClock(60, start=0.0) as clock:
            context = module.TestContext()
            context.deferRedraw = True
            try:
                yield Run(context, clock, module)
            finally:
                context.releaseWindow()
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        renderoptions.reset_env_cache()
        sys.modules.pop(name, None)


def is_red(material):
    red, green, blue = (float(v) for v in tuple(material.baseColor)[:3])
    return red > 0.9 and green < 0.2 and blue < 0.2


def press(run, key):
    """The keypress a GLFW window delivers for a character, through the context's own dispatch."""
    from OpenGLContext.windowsystem.glfw import GLFWKeypressEvent

    run.context.ProcessEvent(GLFWKeypressEvent(run.context, ord(key), (False, False, False)))
    run.frame()
