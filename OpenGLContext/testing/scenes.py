"""A scenegraph drawn in a context, in the test process, frame by frame.

The test conventions that draw -- a still frame's GL work
(:mod:`~OpenGLContext.testing.stillframe`), a geometry under a mirroring
transform (:mod:`~OpenGLContext.testing.mirrored`), an optional layer that
fails (:mod:`~OpenGLContext.testing.layers`) -- each need a real context
around a real scene, drawn one frame at a time. :func:`scene_context` makes
one::

    from OpenGLContext.testing.scenes import scene_context, drawn_image

    with scene_context([shape], size=(96, 96)) as context:
        context.OnDraw(force=1)                 # a frame
        image = drawn_image(context)            # the next one, as pixels
        image = settled_image(context)          # frames until the pass has the whole scene

A test that reads one picture calls :func:`draw_scene`, which opens the
context, draws and releases it::

    image = draw_scene([shape], size=(96, 96), frames=3)

The context is the interactive context of the backend the run settled on
(:func:`OpenGLContext.testingcontext.getInteractive`), or ``base`` where a
project has its own. Its window is hidden, it does not wait for the display's
refresh, and it draws no frame-rate counter; ``environment`` sets any other
``OPENGLCONTEXT_*`` configuration for the scene's life and puts the old values
back afterwards. The window is released through the context, as an
application's is on exit.
"""
from __future__ import annotations

import contextlib
import gc
import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any, Optional

import numpy as np

__all__ = ['SCENE_ENVIRONMENT', 'draw_scene', 'drawn_image', 'scene_context', 'settled_image']

#: What a scene drawn for a test is configured with unless the test says
#: otherwise: a hidden window, no wait for the refresh, no frame-rate counter
#: over the picture, and image-based lighting that does not adapt to how fast
#: the first frames came.
SCENE_ENVIRONMENT: Mapping[str, str] = {
    'OPENGLCONTEXT_HIDDEN': '1',
    'OPENGLCONTEXT_NO_VSYNC': '1',
    'OPENGLCONTEXT_DISABLE_FPS_DISPLAY': '1',
    'OPENGLCONTEXT_IBL': 'analytic',
}


@contextlib.contextmanager
def scene_environment(settings: Mapping[str, str]) -> Iterator[None]:
    """``settings`` in the process's environment for the body, the old values put back afterwards."""
    from OpenGLContext import renderoptions
    before = {name: os.environ.get(name) for name in settings}
    os.environ.update(settings)
    renderoptions.reset_env_cache()
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        renderoptions.reset_env_cache()


@contextlib.contextmanager
def scene_context(children: Any, *, size: tuple[int, int] = (96, 96),
                  environment: Optional[Mapping[str, str]] = None,
                  base: Any = None, software: bool = False, **definition: Any) -> Iterator[Any]:
    """A context drawing a scene of ``children``, current until the block ends.

    ``children`` is a list of nodes, put in a new ``sceneGraph``, or a scene
    root (a loaded document), drawn as it is so that its nodes keep the
    document their urls are resolved against. ``size`` is the window's in
    pixels; ``definition`` names further
    :class:`~OpenGLContext.contextdefinition.ContextDefinition` fields.  The context is desktop GL's, as
    :func:`~OpenGLContext.testing.glcontext.hidden_window`'s is, unless ``api``, ``OPENGLCONTEXT_API`` or the ``base``
    class names another; a context of an API with window systems of its own opens that API's offscreen one unless
    ``windowsystem`` says otherwise.
    Raises :class:`~OpenGLContext.testing.glcontext.GLUnavailable` where no
    core-profile context can be made here, or no CPU rasteriser where ``software`` asks for one.
    """
    from OpenGLContext.render import api as render_api
    from OpenGLContext.testing.glcontext import GLUnavailable, api_unavailable, software_settings, software_unavailable
    settings = dict(SCENE_ENVIRONMENT)
    settings.update(environment or {})
    named = str(definition.get('api') or render_api.environment_api())
    if not named and _takes_gl(base):
        definition['api'] = 'gl'
    wanted_api = str(definition.get('api') or named or getattr(base, 'api', '') or 'gl')
    if software:
        api = wanted_api
        refused = software_unavailable(api)
        if refused:
            raise GLUnavailable(refused)
        fields, wanted = software_settings(api)
        for name, value in fields.items():
            definition.setdefault(name, value)
        settings.update(wanted)
    with scene_environment(settings):
        refused = api_unavailable(
            wanted_api,
            settings.get('OPENGLCONTEXT_PROFILE', 'core'))
        if refused:
            raise GLUnavailable(refused)
        # An API with window systems of its own draws offscreen here: the run's
        # OPENGLCONTEXT_BACKEND names the GL toolkit the test windows open on.
        offscreen = render_api.registration(wanted_api).windowsystem
        if offscreen:
            definition.setdefault('windowsystem', offscreen)
        from OpenGLContext import testingcontext
        from OpenGLContext.contextdefinition import ContextDefinition
        from OpenGLContext.scenegraph import basenodes
        Base = base if base is not None else testingcontext.getInteractive()
        from vrml.vrml97.scenegraph import SceneGraph
        scene: Any
        if isinstance(children, SceneGraph):
            scene = children
        else:
            scene = basenodes.sceneGraph(children=list(children))

        class SceneContext(Base):  # type: ignore[misc,valid-type]  # the backend's class, chosen at run time
            contextDefinition = ContextDefinition(size=tuple(size), **definition)

            def OnInit(self) -> None:
                self.sg = scene

        context = SceneContext()
        context.deferRedraw = True
        try:
            yield context
        finally:
            _release(context)


def _takes_gl(base: Any) -> bool:
    """Whether a context of ``base`` can be given ``gl``: it declares no API that rules it out."""
    declared = getattr(base, 'api', None)
    if declared:
        return False
    supported = getattr(base, 'supportedAPIs', ())
    return not supported or 'gl' in supported


def _release(context: Any) -> None:
    """Let the context's window go, and with it the engine's hold on its pass.

    The window system's release tells the engine's caches the context is
    going, and the render pass cache drops this context's pass.
    """
    context.releaseWindow()
    gc.collect()


def drawn_image(context: Any) -> np.ndarray:
    """Draw a frame and return it as a top-down ``(H, W, 3)`` uint8 array.

    Read as the frame is presented, before the swap, which is where a
    screenshot reads: after the swap the back buffer's contents are
    undefined.
    """
    if not context.windowsystem.drawsWithGL:
        context.OnDraw(force=1)
        frame: np.ndarray = context.windowsystem.readFrame()
        return frame
    from OpenGLContext.capture import read_back_buffer
    frames: list[np.ndarray] = []
    presented = type(context).SwapBuffers

    def reading() -> Any:
        frames.append(read_back_buffer()[0])
        return presented(context)

    context.SwapBuffers = reading
    try:
        context.OnDraw(force=1)
    finally:
        del context.SwapBuffers
    if not frames:
        raise AssertionError('the context drew no frame')
    return frames[-1]


def settled_image(context: Any, limit: int = 600) -> np.ndarray:
    """Draw frames until the context wants no more, and return the last as a top-down ``(H, W, 3)`` uint8 array.

    A pass that makes the objects of a large scene over several frames draws the shapes it has made so far: the WebGPU pass
    makes a few statics a frame (:meth:`~OpenGLContext.context.Context.notePreparing`), and ``quality.temporalAA`` blends frames into
    a history.  The picture returned has every shape of the scene and its resolve over time converged.  Raises
    :class:`AssertionError` where ``limit`` frames were drawn and the context still wants more.
    """
    for _frame in range(max(1, limit)):
        image = drawn_image(context)
        wanted = getattr(context, 'framesToConverge', None)
        preparing = getattr(context, 'shapesPreparing', None)
        if not ((int(wanted()) if callable(wanted) else 0) + (int(preparing()) if callable(preparing) else 0)):
            return image
    raise AssertionError('the context still wanted frames after %d' % limit)


def draw_scene(children: Any, *, frames: int = 1, each: Optional[Callable[[Any], object]] = None,
               settle: bool = False, **definition: Any) -> np.ndarray:
    """A scene of ``children`` drawn in a context of its own, and the last frame as a top-down ``(H, W, 3)`` uint8 array.

    ``definition`` is :func:`scene_context`'s arguments (``size``, ``environment``, ``base``, ``software`` and the
    :class:`~OpenGLContext.contextdefinition.ContextDefinition` fields).  ``frames`` frames are drawn, the last one read.
    With ``settle`` the last of them is followed by as many as the pass needs to have the whole scene
    (:func:`settled_image`).  ``each`` is called with the context after each of the ``frames``, while it is current.
    The context is released before the picture is returned, so a test that asks the context or the render pass anything
    uses :func:`scene_context`.  Raises ``ValueError`` where ``frames`` is less than one.
    """
    if frames < 1:
        raise ValueError('frames is %d: a picture needs at least one frame drawn' % (frames,))
    read = settled_image if settle else drawn_image
    with scene_context(children, **definition) as context:
        for _earlier in range(frames - 1):
            context.OnDraw(force=1)
            if each is not None:
                each(context)
        image = read(context)
        if each is not None:
            each(context)
    return image
