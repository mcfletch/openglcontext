"""A movie's frames as pixels in host memory, for the APIs pyopengl-video does not decode in.

pyopengl-video decodes into textures of a desktop GL context.  A WebGPU, Vulkan or
OpenGL ES context is not one, so :class:`DecodeThread` keeps one of its own on a thread of its own:
the movie is decoded there (:class:`~OpenGLContext.video.playback.Playback`),
each new frame is read back (:class:`HostTarget`), and the device pass writes it
into a texture of its device.  :class:`HostMovie` is one movie played this way, and
:class:`HostPlayback` is one shown in a texture of an OpenGL ES context.
:func:`playback_here` chooses for the current GL or GLES context.

The private context is an EGL pbuffer, or a WGL one on Windows, so the decoders
are those of :doc:`an EGL or WGL context </x3d>`.  Where no such context can be
made, or the movie cannot be decoded in it, there is no frame and the reason is
logged once.
"""
from __future__ import annotations

import atexit
import logging
import queue
import sys
import threading
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any, Optional

import numpy as np

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.device import TextureFormat
from OpenGLContext.video import playback

log = logging.getLogger(__name__)

__all__ = ['DecodeThread', 'HostMovie', 'HostPlayback', 'HostTarget', 'decode_thread', 'playback_here', 'shutdown']


def _private_context() -> Any:
    """A windowless GL context current on the calling thread, which no other thread's choice of API follows."""
    if sys.platform == 'win32':
        from OpenGLContext.backends.windowing.wgl import offscreen  # noqa: PLC0415 this platform's only
        from OpenGLContext import backends  # noqa: PLC0415 with the context
        from OpenGLContext.render import backend as render_backend  # noqa: PLC0415 with the context

        context = offscreen.OffscreenContext(1, 1)
        render_backend.Activation(backends.for_api('gl')).derive().enter()
        return context
    from OpenGLContext.windowsystem.egl import PbufferContext  # noqa: PLC0415 needs an EGL library

    return PbufferContext(width=1, height=1, private=True)


class DecodeThread:
    """A thread with a GL context of its own, which calls are run on.

    The context is made by ``make_context`` at the first call and released by :meth:`close`.  Where it cannot be made,
    every call answers None and the reason is logged once.
    """

    def __init__(self, make_context: Callable[[], Any] = _private_context) -> None:
        self._make = make_context
        self._calls: queue.SimpleQueue[Optional[tuple[Callable[[], Any], Future[Any]]]] = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._closed = False

    def post(self, call: Callable[[], Any]) -> Future[Any]:
        """Queue ``call`` to run on the thread, and answer its future; one already answering None once closed."""
        future: Future[Any] = Future()
        with self._lock:
            if self._closed:
                future.set_result(None)
                return future
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name='movie-decode', daemon=True)
                self._thread.start()
            self._calls.put((call, future))
        return future

    def call(self, call: Callable[[], Any]) -> Any:
        """Run ``call`` on the thread and answer what it does."""
        return self.post(call).result()

    def close(self) -> None:
        """Run what is queued, release the context and end the thread."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            thread = self._thread
            self._calls.put(None)
        if thread is not None:
            thread.join(timeout=10.0)

    def _run(self) -> None:
        context: Any = None
        refused = False
        while (queued := self._calls.get()) is not None:
            call, future = queued
            if context is None and not refused:
                try:
                    context = self._make()
                except Exception as err:  # noqa: BLE001 a machine with no EGL or WGL raises what its binding does
                    refused = True
                    playback.report_once('A MovieTexture is drawn untextured: no GL context to decode in: %s' % (err,))
            try:
                future.set_result(None if refused else call())
            except BaseException as err:  # noqa: BLE001 raised again on the thread that asked
                future.set_exception(err)
        if context is not None:
            context.release()


_shared: Optional[DecodeThread] = None
_shared_lock = threading.Lock()


def decode_thread() -> DecodeThread:
    """The thread the process's movies are decoded on."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = DecodeThread()
        return _shared


def shutdown() -> None:
    """End the shared decoding thread and release its context; movies played after this start another.

    Run as the process exits.
    """
    global _shared
    with _shared_lock:
        held, _shared = _shared, None
    if held is not None:
        held.close()


atexit.register(shutdown)


class HostTarget:
    """Where :class:`~OpenGLContext.video.playback.Playback` copies a frame: an array in host memory.

    ``pixels`` is ``(height, width, 4)`` bytes of sRGB, in the row order of the texture; ``serial`` counts the frames held.
    """

    def __init__(self, size: tuple[int, int], sampler: dict[str, str]) -> None:
        self.size = (int(size[0]), int(size[1]))
        self.sampler = sampler
        self.serial = 0
        self.pixels: Optional[np.ndarray] = None

    def copy_from(self, source: int) -> None:
        """Read the movie-sized frame in texture ``source``, of the current context."""
        from OpenGLContext.render import resources  # noqa: PLC0415 the decoding thread's GL

        texture = resources.adopt_texture(source)
        texture.width, texture.height = self.size
        texture.format = TextureFormat.RGBA8_SRGB
        self.hold(texture.read(floats=False))

    def hold(self, pixels: np.ndarray) -> None:
        """Take ``pixels`` as the frame shown."""
        self.pixels = np.ascontiguousarray(pixels)
        self.serial += 1

    def close(self) -> None:
        """Let go of the frame."""
        self.pixels = None


def _playback(movie: Any, sampler: dict[str, str]) -> Any:
    return playback.Playback(movie, sampler, make_target=HostTarget)


class HostMovie:
    """One movie decoded on ``thread`` into host memory.

    movie -- a pyopengl-video ``Movie``
    sampler -- the texture node's sampler
    make_playback -- what plays it on the decoding thread
    """

    def __init__(self, movie: Any, sampler: dict[str, str], *, thread: Optional[DecodeThread] = None,
                 make_playback: Callable[[Any, dict[str, str]], Any] = _playback) -> None:
        self.movie = movie
        self.sampler = sampler
        self._thread = thread if thread is not None else decode_thread()
        self._make = make_playback
        self._playback: Any = None

    def frame(self, seconds: float) -> Optional[tuple[int, np.ndarray]]:
        """The number and pixels of the frame at ``seconds``; None where the movie is not drawn.

        The number changes when the pixels do.
        """

        def decode() -> Optional[tuple[int, np.ndarray]]:
            if self._playback is None:
                self._playback = self._make(self.movie, self.sampler)
            target = self._playback.texture(seconds)
            if target is None or target.pixels is None:
                return None
            return target.serial, target.pixels

        return self._thread.call(decode)  # type: ignore[no-any-return]  # what decode answered

    def close(self) -> None:
        """Close the player, on the decoding thread; safe from any thread, and does not wait."""
        held, self._playback = self._playback, None
        if held is not None:
            self._thread.post(held.close)


class HostPlayback:
    """One movie shown in one texture of the current context, its frames decoded into host memory by a :class:`HostMovie`.

    Answers what :class:`~OpenGLContext.video.playback.Playback` does: ``movie``, :meth:`texture` and :meth:`close`.
    The arguments are those of :class:`HostMovie`.
    """

    def __init__(self, movie: Any, sampler: dict[str, str], *, thread: Optional[DecodeThread] = None,
                 make_playback: Callable[[Any, dict[str, str]], Any] = _playback) -> None:
        self.movie = movie
        self.sampler = sampler
        self._host = HostMovie(movie, sampler, thread=thread, make_playback=make_playback)
        self._target: Optional[playback.FrameTexture] = None
        self._shown: Optional[int] = None

    def texture(self, seconds: float) -> Optional[playback.FrameTexture]:
        """The texture showing the movie at ``seconds``; None where it is not drawn."""
        frame = self._host.frame(seconds)
        if frame is None:
            return None
        serial, pixels = frame
        if self._target is None:
            self._target = playback.FrameTexture((pixels.shape[1], pixels.shape[0]), self.sampler)
        if serial != self._shown:
            self._target.write(pixels)
            self._shown = serial
        return self._target

    def close(self) -> None:
        """Close the player and delete the texture, in the current context."""
        self._host.close()
        target, self._target = self._target, None
        if target is not None:
            target.close()
        self._shown = None


def playback_here(movie: Any, sampler: dict[str, str]) -> Any:
    """What plays ``movie`` in the current context: a ``Playback`` on desktop OpenGL and a :class:`HostPlayback` on OpenGL ES."""
    if render_backend.current_gl().api == 'gles':
        return HostPlayback(movie, sampler)
    return playback.Playback(movie, sampler)
