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
is destroyed, on whichever thread destroys it.  A thread that has entered none, such as a loader
thread that builds buffers and textures for a context's thread to bind, answers the API of the
activation most recently entered by a context anywhere in the process, so it builds objects on the
binding that context draws with.  With no activation open in the process the answer is the API
``OPENGLCONTEXT_API`` names.
"""
from __future__ import annotations

import threading
import weakref
from collections.abc import Hashable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any, Callable, Optional, Protocol, Union

import numpy as np

from OpenGLContext.render.api import default_api, environment_api, for_api
from OpenGLContext.render.capabilities import DriverReport
from OpenGLContext.render.depthprobe import DepthProbe
from OpenGLContext.render.draws import DrawBackend
from OpenGLContext.render.device import DeviceUnavailable, PolygonMode, UniformBlockLayout
from OpenGLContext.render.programs import ProgramBackend
from OpenGLContext.render.resources import ResourceBackend
from OpenGLContext.render.targets import TargetBackend

__all__ = ['Activation', 'Backend', 'GLFamilyBackend', 'activate', 'current', 'current_gl', 'current_state', 'default_api', 'deactivate', 'memo', 'scratch_state', 'use']


class Backend(Protocol):
    """One graphics API's backend: its name, and what its current context reports about itself."""

    #: The name the API is registered under (``'gl'``, ``'gles'``, ``'webgpu'``; see :mod:`OpenGLContext.render.api`).
    api: str

    #: True where the API draws through calls on the context current on the calling thread, as
    #: OpenGL and OpenGL ES do: the context has a key, a driver report and a pipeline state cache,
    #: and the engine's own passes draw it.  False where it draws through a device the context owns.
    drives_current_context: bool

    def context_key(self) -> Any:
        """A hashable name for the API context that is current on this thread, or None where there is none."""

    def read_driver(self) -> DriverReport:
        """What the current context reports about itself; raises where no context is current."""

    def bind_context(self, handle: Hashable) -> None:
        """Say that ``handle`` is the context the calling thread now draws through; nothing where the API has none."""

    def release_current_context(self) -> bool:
        """Make no context current on the calling thread; True where one was."""

    def end_queries(self) -> None:
        """End the queries running in the current context, which is about to be destroyed."""

    def forget_context(self, handle: Hashable) -> None:
        """Drop what the API holds for the context ``handle``, which is being destroyed."""

    def drawing_pass(self, context: Any, create: bool = True) -> Optional[Any]:
        """The render pass this API holds for ``context``, made at the first ask unless ``create`` is False.

        None where the API holds none: a call-driven API's passes are the engine's, cached under the
        current context (:func:`OpenGLContext.passes.renderpass.current_pass`).  A device-driven API
        returns the callable that draws one frame of ``context``.
        """


class GLFamilyBackend(ResourceBackend, ProgramBackend, DrawBackend, TargetBackend, Backend, Protocol):
    """A backend whose API is driven by calls on the current context: desktop OpenGL and OpenGL ES.

    A WebGPU backend is not one; it makes a device (see :mod:`OpenGLContext.render.device`)
    and records commands through it.  :func:`current_gl` answers the current backend as one of
    these, or raises where it is not.

    The resource, program, draw and target protocols hold the calls that make and use objects.  What is
    declared here is the rest of what the render passes ask the current context.  Every method runs on the
    thread that has the API's context current, and reads the capabilities of that context; where an API lacks
    a feature a method answers ``False`` (a switch the caller can do without), does nothing (a state the draw
    is correct without) or raises :class:`~OpenGLContext.render.device.DeviceUnavailable` (a call the caller
    cannot do without), as each method says.  A call the API refuses raises :attr:`api_error`.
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

    def compatibility_context(self) -> bool:
        """Whether the current context has the fixed-function pipeline: a desktop compatibility profile.  Always False on OpenGL ES."""

    def depth_range(self, near: float, far: float) -> None:
        """Set the window-space range depth maps to, ``near`` and ``far`` in 0 to 1.  Desktop OpenGL takes doubles; OpenGL ES takes floats."""

    def select_no_colour(self) -> None:
        """Point the bound framebuffer's draw and read buffers at nothing, which a depth-only framebuffer needs to be complete."""

    def draw_to_attachments(self, *attachments: int) -> None:
        """Draw to exactly these colour attachments, by number, of the bound framebuffer; a number left out is not drawn to.

        ``ValueError`` where none is given.
        """

    def read_buffer(self, target: int, offset: int, nbytes: int) -> bytes:
        """``nbytes`` of the buffer bound to the binding's ``target`` from byte ``offset``, copied out.

        The range is mapped for reading and copied, which waits for the GPU to finish writing it.  The caller issues
        the memory barrier a compute shader's writes need first.  ``ValueError`` where the range leaves the buffer and
        ``RuntimeError`` where the driver maps no memory for it.
        """

    def read_pixels_rgb(self, x: int, y: int, width: int, height: int) -> np.ndarray:
        """The pixels of the bound read framebuffer's read buffer as a ``(height, width, 3)`` uint8 array, bottom row first; the alpha is dropped."""

    def read_depth_pixel(self, x: int, y: int) -> float:
        """The depth of one pixel of the bound framebuffer, in 0 to 1.

        OpenGL ES cannot read a depth buffer: it answers 1.0, the far plane, and logs that once.  A framebuffer of the
        engine's own reads its depth through :meth:`depth_probe`.
        """

    def read_texture_rgba(
        self, texture: int, width: int, height: int, *, level: int = 0,
        target: Optional[int] = None, layer: Optional[int] = None, floats: bool = True,
    ) -> np.ndarray:
        """One level of the texture named ``texture`` as a ``(height, width, 4)`` array, read through a framebuffer of its own.

        ``target`` is the binding's 2D texture target where it is None, a cube face (``GL_TEXTURE_CUBE_MAP_POSITIVE_X + n``),
        or an array texture's with ``layer`` naming the layer.  ``floats`` answers float32 (the byte over 255 for an 8-bit
        texture) and otherwise the storage type.  ``RuntimeError`` where the format cannot be drawn to, which is also what
        cannot be read this way.  The read framebuffer binding is put back.
        """

    def polygon_mode(self, mode: Union[PolygonMode, int]) -> bool:
        """Draw front and back faces as ``mode``, a :class:`~OpenGLContext.render.device.PolygonMode` or the binding's ``GL_FILL``, ``GL_LINE`` or ``GL_POINT``; whether it was done.

        Desktop OpenGL always does it.  OpenGL ES draws filled surfaces only: it answers True for fill, and False for line
        or point after logging once that surfaces stay filled.
        """

    def disable_attachment_blend(self, attachment: int) -> bool:
        """Stop blending into colour attachment ``attachment`` and leave the others as they are; whether the device could.

        Blending switched on again, by pipeline state or by the API's own call, is on for every attachment.  Desktop OpenGL
        always can.  OpenGL ES below 3.2 has no per-attachment enable, answers False and leaves blending as it was.
        """

    def set_viewport_array(self, rectangles: np.ndarray) -> None:
        """Make viewport ``i`` and scissor rectangle ``i`` the row ``i`` of ``rectangles``, an ``(n, 4)`` array of ``(x, y, width, height)`` in pixels.

        :class:`~OpenGLContext.render.device.DeviceUnavailable` where the context has no viewport arrays (desktop OpenGL before 4.1, and every
        OpenGL ES context); test the ``max_viewports`` limit first.
        """

    def set_clip_distances(self, count: int, previous: int = 0) -> None:
        """Enable clip distances 0 to ``count - 1`` and disable those from ``count`` to ``previous - 1``.

        ``previous`` is how many the caller had enabled.  Desktop OpenGL always has them.  OpenGL ES has them through
        ``EXT_clip_cull_distance`` and does nothing where that is missing.
        """

    def set_depth_clamp(self, enabled: bool) -> bool:
        """Switch depth clamping on or off; False where the device has none (desktop OpenGL before 3.2 without ``ARB_depth_clamp``, OpenGL ES without ``EXT_depth_clamp``)."""

    def set_patch_vertices(self, count: int) -> bool:
        """Make patches of ``count`` vertices the input of the tessellation stages; False where the device has none.

        Desktop OpenGL answers True, and OpenGL ES answers False below 3.2.
        """

    def set_program_point_size(self, enabled: bool) -> bool:
        """Let the vertex shader's ``gl_PointSize`` set the size of a point, or stop it; always True.

        OpenGL ES has no switch and always reads ``gl_PointSize``.
        """

    def set_seamless_cube_maps(self, enabled: bool) -> bool:
        """Filter across the edges of a cube map's faces, or stop; True where cube maps are seamless afterwards.

        OpenGL ES always filters across them and answers True.  A desktop context with the switch answers ``enabled``.
        """

    def set_srgb_framebuffer(self, enabled: bool) -> bool:
        """Switch the conversion of written colour to sRGB for sRGB framebuffers on or off; False where the context has no switch."""

    # -- uniform blocks and loose uniforms: see OpenGLContext.render.uniforms

    def make_uniform_buffer(self, layout: UniformBlockLayout, records: int = 1) -> Any:
        """A new :class:`~OpenGLContext.render.uniforms.UniformBuffer` of ``records`` records of ``layout``."""

    def bind_uniform_blocks(self, program: int, registry: Any = None) -> None:
        """Point the blocks of ``program`` that ``registry`` (default the engine's) names at their binding points."""

    def set_sampler_units(self, program: int, units: Mapping[str, int]) -> None:
        """Give each sampler of ``program`` named in ``units`` its texture unit; a name the program has no uniform for is skipped.

        The program in use is the same after the call.
        """

    def set_foreign(self, program: int, name: str, kind: str, value: Any, location: Optional[int] = None) -> None:
        """Set the loose uniform ``name`` of GLSL type ``kind`` to ``value``, one element or an array of them, in the program in use.

        ``program`` is where ``name`` is looked up, and ``location`` skips the lookup.  A name with no location does nothing.
        """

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

#: The activations entered by a context and not yet closed, oldest first, held weakly so a context
#: dropped without being released does not stay reachable through this list.
_entered: list[weakref.ref[Activation]] = []
_entered_lock = threading.Lock()
#: The newest of :data:`_entered`, read without the lock by threads that have no activation of their own.
_newest: Optional[weakref.ref[Activation]] = None


class Activation:
    """One owner's claim that its backend is the one a thread draws with.

    A :class:`~OpenGLContext.context.Context` makes one and enters it each time it becomes current
    on a thread.  :meth:`close` ends the claim from any thread, so a context destroyed by a thread
    other than the one that drew with it leaves no thread answering its API afterwards.

    A thread of the context's that has a GL context of its own (the upload thread) enters
    :meth:`derive`, an activation with the same backend and a pipeline state cache of its own that
    closes with this one.
    """

    __slots__ = ('backend', 'live', '_state', '_derived', '_children', '_memos', '__weakref__')

    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self.live = True
        self._state: Any = None
        self._derived = False
        self._children: list[weakref.ref[Activation]] = []
        self._memos: dict[object, dict[str, Any]] = {}

    def memo(self, owner: object) -> dict[str, Any]:
        """The table ``owner`` keeps what it reads from this activation's context, made empty at the first ask.

        The table lives and dies with the activation.  ``owner`` is held for as long, so it is an object that
        lives as long as the process, such as a backend's kit.
        """
        table = self._memos.get(owner)
        if table is None:
            table = self._memos[owner] = {}
        return table

    def state(self) -> Any:
        """The pipeline state cache of the context that owns this activation, made at the first ask.

        See :mod:`OpenGLContext.render.state`.  :class:`~OpenGLContext.render.device.DeviceUnavailable`
        where the backend is not a GL-family one, which keeps no pipeline state in a context.
        """
        if self._state is None:
            make = getattr(self.backend, 'make_state_cache', None)
            if make is None:
                raise DeviceUnavailable('the %s backend has no pipeline state cache' % (self.backend.api,))
            self._state = make()
        return self._state

    def derive(self) -> Activation:
        """An activation of this backend for a thread with a GL context of its own, closed when this one closes.

        Its :meth:`state` is a cache of its own: the cache describes the GL context its thread has
        current, which is not the owner's.  Entering it does not change which API threads with no
        activation answer.
        """
        child = Activation(self.backend)
        child._derived = True  # noqa: SLF001 the same class
        with _entered_lock:
            self._children = [ref for ref in self._children if ref() is not None]
            self._children.append(weakref.ref(child))
            child.live = self.live
        return child

    def enter(self) -> None:
        """Make the backend the one the calling thread draws with, until another activation is entered."""
        _local.activation = self
        if not self._derived:
            _enter_process(self)

    def close(self) -> None:
        """End the claim: no thread answers this backend through it, and the calling thread drops it."""
        self.live = False
        if getattr(_local, 'activation', None) is self:
            _local.activation = None
        if not self._derived:
            _leave_process(self)
        with _entered_lock:
            children, self._children = self._children, []
        for ref in children:
            child = ref()
            if child is not None:
                child.close()


def _enter_process(activation: Activation) -> None:
    """Record ``activation`` as the newest one entered in the process."""
    global _newest
    newest = _newest
    if newest is not None and newest() is activation:
        return
    ref = weakref.ref(activation)
    with _entered_lock:
        _entered[:] = [entry for entry in _entered if entry() not in (None, activation)]
        _entered.append(ref)
        _newest = ref


def _leave_process(activation: Activation) -> None:
    """Forget ``activation``; the newest of those left answers for threads with none of their own."""
    global _newest
    with _entered_lock:
        _entered[:] = [entry for entry in _entered if entry() not in (None, activation)]
        _newest = _entered[-1] if _entered else None


def _process_backend() -> Optional[Backend]:
    """The backend of the newest activation still open in the process, or None."""
    global _newest
    ref = _newest
    if ref is None:
        return None
    activation = ref()
    if activation is None or not activation.live:
        # The newest was collected without being closed; the entries that are left apply.
        with _entered_lock:
            _entered[:] = [entry for entry in _entered if (held := entry()) is not None and held.live]
            _newest = _entered[-1] if _entered else None
            ref = _newest
        activation = ref() if ref is not None else None
        if activation is None:
            return None
    return activation.backend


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

    That is the backend of the activation this thread entered last and that is still open.  A
    thread with none, such as a loader thread, takes the backend of the activation a context most
    recently entered anywhere in the process and has not closed: the thread builds objects for a
    context's thread to bind, so it builds them on that context's binding.  Where the process has
    no open activation the backend is the one ``OPENGLCONTEXT_API`` names, and ``gl`` where it
    names none: a thread calling in with no engine context holds a GL context of its own.  A process that draws
    with contexts of two APIs at once has no single answer for such a thread; it gets the API of
    the context entered last.  A thread that draws through a context another thread made enters that
    context's activation first (a context does it in ``setCurrent``).  Code that holds a context
    asks ``context.backend`` instead.
    """
    activation = getattr(_local, 'activation', None)
    if activation is not None and activation.live:
        return activation.backend  # type: ignore[no-any-return]  # a threading.local attribute is Any
    backend = _process_backend()
    if backend is not None:
        return backend
    return for_api(environment_api() or 'gl')


def memo(owner: object) -> Optional[dict[str, Any]]:
    """The table ``owner`` keeps what it reads from the context the calling thread draws with, or None.

    What a long-lived kit (a binding's draw verbs, its uniform buffers) answers from the context it was
    asked about, such as which entry points that context has, is kept here and not in the kit: two
    contexts of one API can differ.  A thread with no open activation of its own has no table, and the
    caller works the answer out each time.  See :meth:`Activation.memo`.
    """
    activation = getattr(_local, 'activation', None)
    if activation is None or not activation.live:
        return None
    table: dict[str, Any] = activation.memo(owner)
    return table


def current_state() -> Any:
    """The pipeline state cache of the context the calling thread draws with.

    A thread with no open activation of its own is given a cache that keeps nothing: the cache
    of a context describes the GL context current on the thread that draws with it, which this
    thread has none of.  It is one object for the thread, emptied at each ask.
    """
    activation = getattr(_local, 'activation', None)
    if activation is not None and activation.live:
        return activation.state()
    return scratch_state(current_gl())


def scratch_state(backend: GLFamilyBackend) -> Any:
    """A pipeline state cache of ``backend`` that belongs to the calling thread and keeps nothing.

    The same object at each ask of one thread, with what it kept dropped.  For a thread that
    has no GL context current, or whose context is another API's, and so has no cache of its own to share.
    """
    held = getattr(_local, 'scratch', None)
    if held is None or held[0] is not backend:
        held = _local.scratch = (backend, backend.make_state_cache())
    cache = held[1]
    cache.forget()
    cache.forget_framebuffers()
    return cache


def current_gl() -> GLFamilyBackend:
    """The current backend as a call-driven one; :class:`~OpenGLContext.render.device.DeviceUnavailable` where it is WebGPU's."""
    backend = current()
    if not backend.drives_current_context:
        raise DeviceUnavailable(
            'the %s backend is not driven by calls on the current context' % (backend.api,))
    return backend  # type: ignore[return-value]  # the gl and gles backends implement GLFamilyBackend
