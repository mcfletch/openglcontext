"""What a context hosts for its application: physics, audio, the scene loader and their like.

:class:`ContextServices` makes each on first use, steps it from the render
queue's frame hooks and closes it with the window. A
:class:`~OpenGLContext.context.Context` keeps one as ``context.services``;
``context.services.physics`` and ``.audio`` are what has been made so far, or
None, and ``context.physics`` and ``context.audio`` make them.
"""
from __future__ import annotations

import logging
import weakref
from typing import TYPE_CHECKING, Any, Optional

from OpenGLContext import renderoptions

if TYPE_CHECKING:
    from OpenGLContext.audio.manager import Audio
    from OpenGLContext.events.animations import Animations
    from OpenGLContext.events.framestep import FrameStep
    from OpenGLContext.events.renderqueue import RenderQueue
    from OpenGLContext.gpuupload import UploadThread
    from OpenGLContext.loaders.sceneloader import SceneLoader
    from OpenGLContext.physics.service import Physics

log = logging.getLogger(__name__)

__all__ = ['ContextServices']

#: What :attr:`ContextServices.uploads` holds before the first ask.
_UNASKED: Any = object()


class ContextServices:
    """The services of one context.

    ``context`` supplies what they are made from: its ``contextDefinition``,
    ``renderQueue`` (a context without one frames nothing), ``redrawRequest``,
    ``captureRun`` and ``telemetry``, ``mark``, ``getSceneGraph``,
    ``triggerRedraw`` and ``stepsPhysics``, and for the upload thread its
    ``windowsystem`` and ``activation``.
    """

    #: The rigid-body world, where one has been made.
    physics: Optional['Physics'] = None
    #: The sounds, where they have been made.
    audio: Optional['Audio'] = None
    #: The background scene loader, once :meth:`make_loader` has made it.
    loader: Optional['SceneLoader'] = None
    #: The upload thread, None where there is none to have.
    uploads: Optional['UploadThread'] = _UNASKED

    _animations: Optional['Animations'] = None
    _steps: 'FrameStep'
    _failure: Optional[tuple[type, str]] = None

    def __init__(self, context: Any) -> None:
        self.context = context
        self._overlays: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()

    def _queue(self) -> Optional['RenderQueue']:
        return getattr(self.context, 'renderQueue', None)

    @property
    def lockstep(self) -> bool:
        """Whether a capture or a session record needs the world run inline."""
        return self.context.captureRun.clock is not None or self.context.telemetry is not None

    def need_physics(self) -> 'Physics':
        """The rigid-body world, made if it has not been.

        A capture or a recorded session runs it inline, so the world is a
        function of the clock and of what the game commanded, and a recorded
        session writes the events its handlers hear to the journal.
        """
        if self.physics is not None:
            return self.physics
        from OpenGLContext.events.framestep import FrameStep  # noqa: PLC0415 only a context with physics needs these
        from OpenGLContext.physics.service import Physics  # noqa: PLC0415 only a context with physics needs it
        from OpenGLContext.physics.settings import definition_for  # noqa: PLC0415 only a context with physics needs it

        context = self.context
        definition = definition_for(context)
        lockstep = self.lockstep
        if lockstep and definition.mode != 'inline':
            definition = definition.replaced(mode='inline')
        request = getattr(context, 'redrawRequest', None)
        service = Physics(definition, wake=None if request is None else request.set,
                          mark=context.mark, recording=lambda: context.telemetry is not None,
                          audio=self.need_audio, mount=self.mount_overlay,
                          render_thread=getattr(context, '_renderThread', None), scene=context.getSceneGraph)
        service.pin_inline(lockstep)
        self._steps = FrameStep(longest=float(definition.maxCatchUp))
        self.physics = service
        queue = self._queue()
        if queue is not None:
            queue.on_frame(self._frame_physics)
        return service

    def pin_physics(self) -> None:
        """Hold a world already made inline while :attr:`lockstep`, and let it go after."""
        if self.physics is not None:
            self.physics.pin_inline(self.lockstep)

    def mount_overlay(self, node: Any, on: bool) -> None:
        """Put ``node`` into the scene the context draws, once, or take it out.

        A node mounted in a scene the context no longer draws is moved to the
        one it draws now.
        """
        scene = self.context.getSceneGraph() if on else None
        previous = self._overlays.get(node)
        if previous is not None and previous is scene and node in scene.children:
            return
        self._overlays.pop(node, None)
        if previous is not None and node in previous.children:
            previous.children.remove(node)
        if scene is not None:
            scene.children.append(node)
            self._overlays[node] = scene

    def _frame_physics(self) -> None:
        """Give the world its share of the frame, after ``OnIdle`` and before the draw."""
        service = self.physics
        if service is None or not self.context.stepsPhysics:
            return
        from OpenGLContext.events import systemtime  # noqa: PLC0415 only a context with physics reads the clock

        try:
            moving = service.frame(self._steps.step(systemtime.systemTime()))
        except Exception as error:  # noqa: BLE001 the frame is drawn whatever physics did
            signature = (type(error), str(error))
            if self._failure != signature:
                self._failure = signature
                log.exception('the physics frame failed')
            return
        if moving:
            self.context.triggerRedraw(1)

    def need_audio(self) -> 'Audio':
        """The sounds, made if they have not been."""
        if self.audio is not None:
            return self.audio
        from OpenGLContext.audio.manager import Audio  # noqa: PLC0415 only a context with sounds needs it

        self.audio = Audio(self.context, render_thread=getattr(self.context, '_renderThread', None))
        queue = self._queue()
        if queue is not None:
            queue.on_frame(self._frame_audio)
        return self.audio

    def _frame_audio(self) -> None:
        if self.audio is not None:
            self.audio.frame()

    def animations(self) -> 'Animations':
        """The context's :class:`~OpenGLContext.events.animations.Animations`, made on first use."""
        if self._animations is None:
            from OpenGLContext.events.animations import Animations  # noqa: PLC0415 only an animated context needs it

            self._animations = Animations()
            queue = self._queue()
            if queue is not None:
                queue.on_frame(self._frame_animations)
        return self._animations

    def _frame_animations(self) -> None:
        """Step the animations, after ``OnIdle`` and before the draw."""
        from OpenGLContext.events import systemtime  # noqa: PLC0415 only an animated context reads the clock

        assert self._animations is not None
        if self._animations.frame(systemtime.systemTime()):
            self.context.triggerRedraw(1)

    def make_loader(self, queue: 'RenderQueue') -> 'SceneLoader':
        """A background loader for the context that delivers through ``queue``."""
        from OpenGLContext.loaders.sceneloader import SceneLoader  # noqa: PLC0415 read when a context is built

        self.loader = SceneLoader(owner=self.context, queue=queue)
        return self.loader

    def close_loader(self) -> None:
        """Close the loader, where there is one."""
        if self.loader is not None:
            self.loader.close()

    def upload_thread(self) -> Optional['UploadThread']:
        """The thread that makes buffers and textures for the loaders, or None.

        Made by the first call. See :meth:`Context.uploadThread
        <OpenGLContext.context.Context.uploadThread>`.
        """
        if self.uploads is not _UNASKED:
            return self.uploads
        context = self.context
        uploads: Optional['UploadThread'] = None
        if renderoptions.flag(context.contextDefinition, 'backgroundUploads',
                              renderoptions.env_flag('OPENGLCONTEXT_BACKGROUND_UPLOADS', False)):
            from OpenGLContext.gpuupload import UploadThread  # noqa: PLC0415 only where uploads are asked for

            try:
                shared = context.windowsystem.sharedContext()
                if shared is not None:
                    # Bound if it is not, for the handle the shared context is told it shares with.
                    uploads = UploadThread(
                        shared, parent=context.windowsystem.makeCurrent(), activation=context.activation)
            except Exception as error:
                log.warning('Uploads from a thread of its own are not available: %s', error)
        self.uploads = uploads
        return uploads

    def end_uploads(self) -> None:
        """End the upload thread, where one was made, which hands what it made to the context."""
        uploads, self.uploads = self.uploads, _UNASKED
        if uploads is not None and uploads is not _UNASKED:
            uploads.close()

    def close(self) -> None:
        """End the upload thread, stop the physics worker and close the audio."""
        self.end_uploads()
        queue = self._queue()
        service, self.physics = self.physics, None
        if service is not None:
            service.close()
            if queue is not None:
                queue.remove_on_frame(self._frame_physics)
        sounds, self.audio = self.audio, None
        if sounds is not None:
            sounds.close()
            if queue is not None:
                queue.remove_on_frame(self._frame_audio)
