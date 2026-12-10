"""GL work made on a thread of its own, through a context that shares the window's.

Making a buffer or a texture is the slow part of a streamed tile's first frame:
the driver allocates it and copies the data in, and the render thread waits.
:class:`UploadThread` owns a second GL context that shares its buffers and
textures with the window's (:meth:`WindowSystem.sharedContext
<OpenGLContext.windowsystem.base.WindowSystem.sharedContext>`) and runs the
jobs it is given on a thread of its own. The call that made the job returns
once the GL has finished the commands it issued, so what the render thread is
then handed is complete: it binds the buffer or texture and draws.

Vertex arrays, framebuffers and the state of a context are not shared, so
those are made by the render thread; see
:meth:`PBRMesh.prepare <OpenGLContext.scenegraph.pbrmesh.PBRMesh.prepare>`.
"""
from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable, Hashable
from concurrent.futures import Future
from typing import Any, Optional, TypeVar

from OpenGLContext import contextresources
from OpenGLContext.render import resources
from OpenGLContext.render.backend import Activation
from OpenGLContext.windowsystem.base import SharedContext

__all__ = ['UploadThread', 'UploadThreadClosed']

log = logging.getLogger(__name__)

T = TypeVar('T')


class UploadThreadClosed(RuntimeError):
    """A job was given to an :class:`UploadThread` after it was closed"""


class UploadThread:
    """A thread with a GL context of its own that shares its objects with a window's

    ``parent`` is the handle of the window's context (``WindowSystem.glHandle``
    with that context current): PyOpenGL is told the two share objects
    (:func:`OpenGL.dispatch.share_context`), so a buffer made here is deleted
    from the render thread, and the other way round.

    ``activation`` is the :class:`~OpenGLContext.render.backend.Activation` of the context that owns the
    window: the upload thread enters one derived from it, so it draws with that context's API with a
    pipeline state cache of its own, and stops answering the API when the context closes.

    :meth:`run` is called from any thread but the upload thread's own. Jobs run
    one at a time in the order they arrive. :meth:`close` is called by the
    thread that owns the window system, and destroys the context.
    """

    def __init__(self, shared: SharedContext, *, parent: Optional[Hashable] = None,
                 activation: Optional[Activation] = None, name: str = 'gl-upload') -> None:
        self._shared = shared
        self._parent = parent
        self._activation = activation
        self._jobs: queue.SimpleQueue[Optional[tuple[Callable[[], Any], Future[Any]]]] = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._closed = False
        #: The handle of the thread's own context, once it is current there.
        self._handle: Optional[Hashable] = None
        started: Future[None] = Future()
        self.thread = threading.Thread(target=self._work, args=(started,), name=name, daemon=True)
        self.thread.start()
        try:
            started.result()
        except BaseException:
            self.thread.join()
            shared.destroy()
            raise

    def submit(self, job: Callable[[], T]) -> Future[T]:
        """Give ``job`` to the upload thread and answer at once with the future of what it returns

        The future is done once the GL has finished the job's commands; one the job raises is its exception.
        Raises :class:`UploadThreadClosed` where the thread is closed.
        """
        future: Future[T] = Future()
        with self._lock:
            if self._closed:
                raise UploadThreadClosed('the upload thread is closed')
            self._jobs.put((job, future))
        return future

    def run(self, job: Callable[[], T]) -> T:
        """Run ``job`` on the upload thread, with its context current, and answer what it returns

        An exception the job raises is raised here. The answer comes once the
        GL has finished the job's commands.
        """
        return self.submit(job).result()

    def close(self) -> None:
        """Finish the jobs already given, end the thread and destroy its context; harmless when repeated"""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._jobs.put(None)
        self.thread.join()
        self._shared.destroy()
        if self._handle is not None:
            contextresources.shared_context_ended(
                contextresources.key_for(self._handle),
                None if self._parent is None else contextresources.key_for(self._parent))

    def _work(self, started: Future[None]) -> None:
        handle: Optional[Hashable] = None
        own: Optional[Activation] = None
        try:
            self._shared.make_current()
            if self._activation is not None:
                own = self._activation.derive()
                own.enter()
            handle = self._handle = contextresources.current_handle()
            if self._parent is not None and handle is not None:
                resources.share_context(handle, self._parent)
        except BaseException as error:
            started.set_exception(error)
            if own is not None:
                own.close()
            self._shared.release_current()
            return
        started.set_result(None)
        try:
            while True:
                item = self._jobs.get()
                if item is None:
                    return
                self._execute(*item)
                item = None     # its future holds the job's answer, which is the caller's
        finally:
            if handle is not None:
                resources.forget_context(handle)
            if own is not None:
                own.close()
            self._shared.release_current()

    @staticmethod
    def _execute(job: Callable[[], Any], future: Future[Any]) -> None:
        """Run one job and settle its future.

        A method of its own so that what the job returned belongs to the caller
        alone: held in the loop's locals, a buffer would outlive its last
        reference until the next job arrived.
        """
        if not future.set_running_or_notify_cancel():
            return
        try:
            try:
                result = job()
            finally:
                resources.finish()
        except BaseException as error:
            future.set_exception(error)
        else:
            future.set_result(result)
