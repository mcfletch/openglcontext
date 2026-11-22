"""The object that stands for one graphics API, and which one the calling thread draws with.

A :class:`Backend` is the API's side of everything the engine asks that is not a
resource: what the current context reports about itself, the shader text its
compiler takes, the calls the API spells its own way and the depth probe.  The
implementations are the packages of ``OpenGLContext.backends``; this module names
none of them and imports no API.  Callers use the module-level functions of
:mod:`~OpenGLContext.render.shading` and :mod:`~OpenGLContext.render.immediate`,
which answer through :func:`current`.

A context owns its backend (``context.backend``) and code that holds a context asks it.  The
thread-local :func:`current` answers is GL's own "current context" model: it names the API of the
context the calling thread made current, through an :class:`Activation` the context closes when it
is destroyed, on whichever thread destroys it.  A thread with no open activation takes the API
``OPENGLCONTEXT_API`` names.
"""
from __future__ import annotations

import importlib
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any, Callable, Optional, Protocol, Union

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.render.capabilities import DriverReport
from OpenGLContext.render.depthprobe import DepthProbe
from OpenGLContext.render.draws import DrawBackend
from OpenGLContext.render.device import DeviceUnavailable, PolygonMode, UniformBlockLayout
from OpenGLContext.render.programs import ProgramBackend
from OpenGLContext.render.resources import ResourceBackend
from OpenGLContext.render.targets import TargetBackend

__all__ = ['Activation', 'Backend', 'GLFamilyBackend', 'activate', 'current', 'current_gl', 'current_state', 'default_api', 'deactivate', 'use']


class Backend(Protocol):
    """One graphics API's backend: its name, and what its current context reports about itself."""

    #: ``'gl'``, ``'gles'`` or ``'webgpu'``.
    api: str

    def context_key(self) -> Any:
        """A hashable name for the API context that is current on this thread, or None where there is none."""

    def read_driver(self) -> DriverReport:
        """What the current context reports about itself; raises where no context is current."""



class GLFamilyBackend(ResourceBackend, ProgramBackend, DrawBackend, TargetBackend, Backend, Protocol):
    """A backend whose API is driven by calls on the current context: desktop OpenGL and OpenGL ES.

    A WebGPU backend is not one; it makes a device (see :mod:`OpenGLContext.render.device`)
    and records commands through it.  :func:`current_gl` answers the current backend as one of
    these, or raises where it is not.
    """

    #: The exception class the API's binding raises for an error in a call (PyOpenGL's ``GLError``).
    api_error: type[Exception]

    # -- shader text and compiling: see OpenGLContext.render.shading

    def translate_shader(self, source: str, stage: Optional[str] = None) -> str:
        """``source`` as the API's compiler takes it; ``stage`` is ``'vertex'``, ``'fragment'``, ``'geometry'`` or ``'compute'``."""

    def compile_shader(self, source: Any, shader_type: int) -> int:
        """Compile source of any form ``render.shading.compileShader`` takes."""

    def compile_program(self, *shaders: int, **named: Any) -> int:
        """Link compiled shaders; ``validate=False`` skips validation."""

    # -- calls made on the current context: see OpenGLContext.render.immediate

    def compatibility_context(self) -> bool: ...
    def depth_range(self, near: float, far: float) -> None: ...
    def select_no_colour(self) -> None: ...
    def draw_to_attachments(self, *attachments: int) -> None: ...
    def read_buffer(self, target: int, offset: int, nbytes: int) -> bytes: ...
    def read_pixels_rgb(self, x: int, y: int, width: int, height: int) -> np.ndarray: ...
    def read_depth_pixel(self, x: int, y: int) -> float: ...

    def read_texture_rgba(
        self, texture: int, width: int, height: int, *, level: int = 0,
        target: Optional[int] = None, layer: Optional[int] = None, floats: bool = True,
    ) -> np.ndarray: ...

    def polygon_mode(self, mode: Union[PolygonMode, int]) -> bool: ...
    def disable_attachment_blend(self, attachment: int) -> bool: ...
    def set_viewport_array(self, rectangles: np.ndarray) -> None: ...
    def set_clip_distances(self, count: int, previous: int = 0) -> None: ...
    def set_depth_clamp(self, enabled: bool) -> bool: ...
    def set_patch_vertices(self, count: int) -> bool: ...
    def set_program_point_size(self, enabled: bool) -> bool: ...
    def set_seamless_cube_maps(self, enabled: bool) -> bool: ...
    def set_srgb_framebuffer(self, enabled: bool) -> bool: ...

    # -- uniform blocks and loose uniforms: see OpenGLContext.render.uniforms

    def make_uniform_buffer(self, layout: UniformBlockLayout, records: int = 1) -> Any:
        """A new :class:`~OpenGLContext.render.uniforms.UniformBuffer` of ``records`` records of ``layout``."""

    def bind_uniform_blocks(self, program: int, registry: Any = None) -> None:
        """Point the blocks of ``program`` that ``registry`` (default the engine's) names at their binding points."""

    def set_sampler_units(self, program: int, units: Mapping[str, int]) -> None: ...
    def set_foreign(self, program: int, name: str, kind: str, value: Any, location: Optional[int] = None) -> None: ...
    def foreign_setter(self, kind: str) -> Callable[..., None]:
        """A function ``set(location, value)`` for loose uniforms of the GLSL type ``kind``."""


    def read_state(self) -> dict[str, Any]:
        """The named state variables of the current context, for :class:`OpenGLContext.debug.state.State`; :class:`~OpenGLContext.render.device.DeviceUnavailable` where the API has no such tables."""

    def list_extensions(self) -> list[bytes]:
        """The names of the extensions the current context lists."""

    def list_glu_extensions(self) -> list[bytes]:
        """The names of the extensions the GLU library lists; empty where the API has no GLU."""

    def depth_probe(self) -> DepthProbe:
        """A new depth probe for the current context; see :mod:`OpenGLContext.render.depthprobe`."""

    def make_state_cache(self) -> Any:
        """A new pipeline state cache for one context; see :mod:`OpenGLContext.render.state`."""


_local = threading.local()


def default_api() -> str:
    """The API a context uses where its definition names none: ``OPENGLCONTEXT_API``, else ``gl``."""
    return renderoptions.env_choice('OPENGLCONTEXT_API', renderoptions.CHOICES['api'], {}, 'gl')


class Activation:
    """One owner's claim that its backend is the one a thread draws with.

    A :class:`~OpenGLContext.context.Context` makes one and enters it each time it becomes current
    on a thread.  :meth:`close` ends the claim from any thread, so a context destroyed by a thread
    other than the one that drew with it leaves no thread answering its API afterwards.
    """

    __slots__ = ('backend', 'live', '_state')

    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self.live = True
        self._state: Any = None

    def state(self) -> Any:
        """The pipeline state cache of the context that owns this activation, made at the first ask.

        See :mod:`OpenGLContext.render.state`.
        """
        if self._state is None:
            self._state = self.backend.make_state_cache()  # type: ignore[attr-defined]  # only the GL-family backends have one
        return self._state

    def enter(self) -> None:
        """Make the backend the one the calling thread draws with, until another activation is entered."""
        _local.activation = self

    def close(self) -> None:
        """End the claim: no thread answers this backend through it, and the calling thread forgets it."""
        self.live = False
        if getattr(_local, 'activation', None) is self:
            _local.activation = None


def activate(backend: Backend) -> Activation:
    """Make ``backend`` the one the calling thread draws with; the activation that is closed to end it."""
    activation = Activation(backend)
    activation.enter()
    return activation


def deactivate(backend: Backend) -> None:
    """End the calling thread's activation where it is of ``backend``; another thread's is left as it is."""
    activation = getattr(_local, 'activation', None)
    if activation is not None and activation.backend is backend:
        activation.close()


@contextmanager
def use(backend: Backend) -> Iterator[Backend]:
    """Draw with ``backend`` on this thread for the body, and put the previous activation back after it."""
    before = getattr(_local, 'activation', None)
    activation = activate(backend)
    try:
        yield backend
    finally:
        activation.close()
        if before is not None and before.live:
            before.enter()


def current() -> Backend:
    """The backend the calling thread draws with.

    That is the backend of the activation this thread entered last and that is still open.  A thread
    with none, such as a loader thread that makes no GL calls, takes the backend ``OPENGLCONTEXT_API``
    names.  Another thread's activation never answers: a thread that draws through a context another
    thread made enters that context's activation first (a context does it in ``setCurrent``).
    Code that holds a context asks ``context.backend`` instead.
    """
    activation = getattr(_local, 'activation', None)
    if activation is not None and activation.live:
        return activation.backend  # type: ignore[no-any-return]  # a threading.local attribute is Any
    return _named(default_api())


def current_state() -> Any:
    """The pipeline state cache of the context the calling thread draws with.

    A thread with no open activation is given a cache that remembers nothing.
    """
    activation = getattr(_local, 'activation', None)
    if activation is not None and activation.live:
        return activation.state()
    return current_gl().make_state_cache()


def current_gl() -> GLFamilyBackend:
    """The current backend as a call-driven one; :class:`~OpenGLContext.render.device.DeviceUnavailable` where it is WebGPU's."""
    backend = current()
    if backend.api not in ('gl', 'gles'):
        raise DeviceUnavailable(
            'the %s backend is not driven by calls on the current context' % (backend.api,))
    return backend  # type: ignore[return-value]  # the gl and gles backends implement GLFamilyBackend


def _named(api: str) -> Backend:
    """The backend for ``api``, looked up in ``OpenGLContext.backends`` at the call so this module imports none."""
    backends = importlib.import_module('OpenGLContext.backends')
    return backends.for_api(api)  # type: ignore[no-any-return]  # a module found by name is Any
