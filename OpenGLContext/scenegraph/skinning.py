"""Where a skinned figure's joint matrices live on the GPU.

Linear-blend skinning is the same short sum for every vertex of a body --
four joint matrices, weighted -- and doing it on the CPU means both the sum
*and* a re-upload of every deformed position, normal and tangent, every frame,
for every figure. Done in the vertex shader instead, the only thing that
crosses the bus per frame is the **joint palette**: one matrix per joint, a few
kilobytes for a crowd rather than a few megabytes.

:class:`JointPalette` is that palette, and it is **one buffer for the whole
context**, not one per figure. Every skinned mesh reserves a range of it and
writes its own matrices into that range; the shader reads the range starting at
the ``jointBase`` uniform it is given. One buffer because a crowd wants one
bind and one draw loop -- and because a buffer a compute shader fills for every
figure at once is the same buffer, reserved the same way.

The buffer is read by the vertex shader as a **texture buffer** (``samplerBuffer``,
GL 3.1), which puts no ceiling on how many joints a scene may hold, unlike a
uniform block. Each matrix is four RGBA32F texels, one per row of the row-vector
matrix the rest of the renderer uses, so ``mat4(r0, r1, r2, r3)`` in GLSL --
whose constructor takes columns -- yields the transpose, and multiplying a
column vector by it is the row-vector transform.
"""

from __future__ import annotations

import logging
import weakref
from collections import deque
from typing import Any, Optional, Protocol

import numpy as np
from OpenGLContext.render import resources
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import BufferHint, BufferUsage, TextureFormat, TextureKind
from OpenGLContext.scenegraph.meshpool import RangeAllocator

__all__ = ['JointPalette', 'MATRIX_FLOATS', 'SKIN_PALETTE_UNIT', 'PREVIOUS_PALETTE_UNIT', 'previous_palette_supported',
           'RangedPalette', 'device_backend', 'gpu_skinning_is_enabled', 'palette_for', 'palette_supported', 'ranges_for']

#: Floats per joint matrix in the palette (four RGBA32F texels).
MATRIX_FLOATS = 16

#: Texture unit the vertex shader reads the palette from. Above every fragment
#: sampler the PBR program assigns, so the two never contend for a unit; a
#: driver whose combined budget does not reach it keeps skinning on the CPU.
SKIN_PALETTE_UNIT = 30

#: Texture unit of the palette as it was a frame ago, which a frame that draws motion skins its previous pose from. A unit of its own: the
#: lit program has a sampler of another type on every unit below it, and two samplers of different types on one unit fail the draw.
PREVIOUS_PALETTE_UNIT = 44

#: Joints the palette is made to hold before it has to grow. A crowd of a
#: hundred fifty-seven-bone figures fits without a reallocation.
log = logging.getLogger(__name__)

INITIAL_JOINTS = 8192

_PALETTE_ATTR = '_oglc_joint_palette'


def gpu_skinning_is_enabled(source: Any = None) -> bool:
    """Whether skinning runs in the vertex shader (``OPENGLCONTEXT_GPU_SKINNING``).

    On by default. Off puts the deform back on the CPU, which is the reference
    the shader is measured against and the path a driver without the sampler
    budget for a palette falls back to; a capture that wants byte-stable output
    from either can pin it.
    """
    from OpenGLContext import renderoptions
    default = renderoptions.env_flag('OPENGLCONTEXT_GPU_SKINNING', True)
    if source is None:
        return default
    return renderoptions.flag(source, 'gpuSkinning', default)


def palette_supported() -> bool:
    """Whether this driver has a texture unit to spare for the palette."""
    combined = RenderCapabilities.detect().limit('max_combined_texture_units')
    return combined is not None and combined > SKIN_PALETTE_UNIT


def previous_palette_supported() -> bool:
    """Whether this driver has a texture unit for the palette of the frame before, besides the palette's."""
    combined = RenderCapabilities.detect().limit('max_combined_texture_units')
    return combined is not None and combined > PREVIOUS_PALETTE_UNIT


class JointPalette:
    """One growable GPU buffer of joint matrices, shared by every skinned mesh.

    A mesh calls :meth:`reserve` once for its joint count and keeps the base it
    is given; :meth:`write` puts that mesh's matrices at the base each frame,
    and :meth:`bind` makes the whole buffer readable by the shader. A range is
    never moved, so a base stays valid while its owner is alive. When an owner is
    collected its range is returned, from any thread, and the next :meth:`reserve`
    can take it, so a crowd streamed in and out holds the buffer to the figures in
    view.
    """

    def __init__(self, capacity: int = INITIAL_JOINTS) -> None:
        self.capacity = int(max(1, capacity))
        #: The joints that are free.
        self._ranges = RangeAllocator(self.capacity)
        #: Each owner's first joint index, forgotten with the owner.
        self._reserved: "weakref.WeakKeyDictionary[Any, int]" = weakref.WeakKeyDictionary()
        #: The ranges of collected owners, as ``(base, joints)``; a finalizer on any thread appends here and
        #: :meth:`reserve` gives them back to the allocator.
        self._returned: "deque[tuple[int, int]]" = deque()
        self._buffer = resources.create_buffer(
            BufferUsage.TEXEL | BufferUsage.STORAGE, self.capacity * MATRIX_FLOATS * 4, hint=BufferHint.DYNAMIC)
        self._texture = resources.new_texture(TextureKind.TEXEL_BUFFER)
        self._attach()
        #: The buffer and texture of the palette as the frame before left it, once :meth:`track_previous` has been
        #: asked for; each frame :meth:`begin_frame` copies the current buffer into it.
        self._previous_buffer: Any = None
        self._previous_texture: Any = None
        #: The frames begun since tracking started: from the second, the previous buffer holds a whole frame's pose.
        self.frames_tracked = 0

    @property
    def buffer(self) -> int:
        """The GL name of the buffer the matrices are in, which the compute skinning writes."""
        return self._buffer.id

    @property
    def tracks_previous(self) -> bool:
        """Whether the palette of the frame before is kept and readable on :data:`PREVIOUS_PALETTE_UNIT`."""
        return self._previous_buffer is not None

    def track_previous(self) -> bool:
        """Keep the palette of the frame before beside the current one; False where the driver has no unit for it.

        From the next :meth:`begin_frame` the shader can read each joint's matrix as it was a frame ago.
        """
        if self._previous_buffer is not None:
            return True
        if not previous_palette_supported():
            return False
        self._previous_buffer = resources.create_buffer(
            BufferUsage.TEXEL | BufferUsage.STORAGE, self.capacity * MATRIX_FLOATS * 4, hint=BufferHint.DYNAMIC)
        self._previous_texture = resources.new_texture(TextureKind.TEXEL_BUFFER)
        self._attach_previous()
        return True

    def begin_frame(self) -> None:
        """Start a frame: the previous palette becomes a copy of the palette as the frame before left it.

        Done on the GPU before anything of this frame is written, so a joint the frame does not touch keeps its
        matrix in both.
        """
        if self._previous_buffer is None:
            return
        self._previous_buffer.copy_from(self._buffer, min(self._buffer.size, self._previous_buffer.size))
        self.frames_tracked += 1

    @property
    def previous_ready(self) -> bool:
        """Whether the previous buffer holds the pose of a whole frame drawn while tracking."""
        return self._previous_buffer is not None and self.frames_tracked >= 2

    @property
    def texture(self) -> int:
        """The GL name of the texture the vertex shader reads the buffer through."""
        return self._texture.id

    @property
    def used(self) -> int:
        """The joints in ranges that owners hold"""
        return self.capacity - self._ranges.free

    # -- ranges ------------------------------------------------------------
    def reserve(self, owner: Any, joints: int) -> int:
        """The first joint index of a range of ``joints``, made on first ask.

        Keyed by the owner, so a mesh asking again gets the range it already
        has rather than another one. The range of a collected owner is given
        out again, and the buffer grows only where no free range is long enough.
        """
        owner = _palette_owner(owner)
        found = self._reserved.get(owner)
        if found is not None:
            return found
        joints = int(joints)
        if joints <= 0:
            return 0
        while self._returned:
            self._ranges.release(*self._returned.popleft())
        base = self._ranges.allocate(joints)
        while base is None:
            self._grow(self.capacity + joints)
            base = self._ranges.allocate(joints)
        self._reserved[owner] = base
        weakref.finalize(owner, self._returned.append, (base, joints)).atexit = False  # type: ignore[misc]  # typeshed puts atexit beside an empty __slots__; CPython makes it a property
        return base

    def reserved_base(self, owner: Any) -> Optional[int]:
        """The range this owner already holds, or None if it holds none."""
        return self._reserved.get(_palette_owner(owner))

    def _grow(self, wanted: int) -> None:
        """Make the buffer big enough for ``wanted`` joints, keeping what is in it.

        Doubling, so a scene that streams figures in reallocates a handful of
        times rather than once per figure. What was written before is not
        copied across: every range is rewritten by its owner each frame, so a
        frame's worth of matrices is all that is ever at stake.
        """
        capacity = self.capacity
        while capacity < wanted:
            capacity *= 2
        self.capacity = capacity
        self._ranges.grow(capacity)
        self._buffer.replace(size=capacity * MATRIX_FLOATS * 4)
        if self._previous_buffer is not None:
            self._previous_buffer.replace(size=capacity * MATRIX_FLOATS * 4)
            self._attach_previous()
        # A texture buffer takes its extent from the buffer object as it stands,
        # so a reallocated buffer has to be attached again for the shader to see
        # past the old end of it.
        self._attach()

    # -- the frame ---------------------------------------------------------
    def write(self, base: int, matrices: np.ndarray) -> None:
        """Put a ``(J, 4, 4)`` stack of row-vector matrices at ``base``."""
        data = np.ascontiguousarray(matrices, dtype=np.float32)
        self._buffer.write(data, base * MATRIX_FLOATS * 4)

    def write_runs(self, entries: Any) -> int:
        """Write many ``(base, matrices)`` pairs, joining the ones that adjoin.

        A crowd's figures take their ranges in the order they were first drawn,
        so a build's figures hold one long run between them and the whole crowd
        is a single upload rather than one per body. Returns how many uploads it
        came to.
        """
        pending = sorted(entries, key=lambda item: item[0])
        if not pending:
            return 0
        uploads = 0
        run: list = []
        start = expected = pending[0][0]
        for base, matrices in pending:
            if base != expected and run:
                self._write_run(start, run)
                uploads += 1
                run, start = [], base
            run.append(np.ascontiguousarray(matrices, dtype=np.float32))
            if not len(run) - 1:
                start = base
            expected = base + len(matrices)
        if run:
            self._write_run(start, run)
            uploads += 1
        return uploads

    def _write_run(self, base: int, run: list) -> None:
        data = run[0] if len(run) == 1 else np.concatenate(run)
        self._buffer.write(data, base * MATRIX_FLOATS * 4)

    def _attach(self, unit: int = SKIN_PALETTE_UNIT) -> None:
        """Point the palette texture at the buffer and leave it bound to its unit.

        Bound once and left there rather than re-bound per draw: the unit is
        above every one the material, shadow and IBL samplers use, so nothing
        else in a frame disturbs it, and a crowd of skinned meshes then costs
        no texture binds at all.
        """
        self._texture.bind(unit)
        self._texture.attach_buffer(self._buffer, TextureFormat.RGBA32_FLOAT)
        resources.select_texture_unit(0)

    def _attach_previous(self) -> None:
        assert self._previous_texture is not None and self._previous_buffer is not None
        self._previous_texture.bind(PREVIOUS_PALETTE_UNIT)
        self._previous_texture.attach_buffer(self._previous_buffer, TextureFormat.RGBA32_FLOAT)
        resources.select_texture_unit(0)

    def release(self) -> None:
        """Delete the buffer and its texture. Needs the owning context current."""
        for held in (self._texture, self._buffer, self._previous_texture, self._previous_buffer):
            if held is None:
                continue
            try:
                held.delete()
            except Exception as err:
                log.debug('Deleting the joint palette failed: %s', err)


def _palette_owner(mesh: Any) -> Any:
    """Which mesh's range a mesh reads from.

    A figure's coarse level is the same body as its fine one, posed by the same
    skin, so the two are handed identical matrices; giving them one range means
    writing those matrices once and holding them once.
    """
    seen = set()
    peer = getattr(mesh, '_palette_peer', None)
    while peer is not None and id(peer) not in seen:
        seen.add(id(mesh))
        mesh, peer = peer, getattr(peer, '_palette_peer', None)
    return mesh


def device_backend(mode: Any) -> Any:
    """The backend of the context ``mode`` is, or belongs to, where that API draws through a device; None for a call-driven API or a ``mode`` with no context."""
    target = getattr(mode, 'context', None) or mode
    backend = getattr(target, 'backend', None)
    if backend is None or backend.drives_current_context:
        return None
    return backend


def palette_for(mode: Any) -> Optional[JointPalette]:
    """The context's joint palette, made on first ask; None where it cannot be.

    Hung off the context rather than the render pass, because the ranges a mesh
    holds have to outlive any one frame and any one pass.
    """
    target = getattr(mode, 'context', None) or mode
    found = getattr(target, _PALETTE_ATTR, None)
    if found is not None:
        return found if found is not False else None
    if not palette_supported():
        try:
            setattr(target, _PALETTE_ATTR, False)
        except Exception:
            pass
        return None
    palette = JointPalette()
    try:
        setattr(target, _PALETTE_ATTR, palette)
    except Exception:       # pragma: no cover - a mode that refuses attributes
        pass
    return palette


class RangedPalette(Protocol):
    """What a mesh and a compute skeleton ask of a joint palette whichever API owns it."""

    @property
    def buffer(self) -> Any:
        """The device buffer the matrices are in, which a compute shader writes."""

    def reserve(self, owner: Any, joints: int) -> int:
        """The first joint of ``owner``'s range of ``joints``, made on first ask."""

    def reserved_base(self, owner: Any) -> Optional[int]:
        """The range ``owner`` holds, or None if it holds none."""


def ranges_for(mode: Any) -> Optional[RangedPalette]:
    """The joint palette of the context ``mode`` is or belongs to, whatever its API; None where it has none.

    On WebGPU the device's :class:`~OpenGLContext.passes.webgpuskin.SkinPalette`, which the pass keeps; on GL
    :func:`palette_for`.
    """
    backend = device_backend(mode)
    if backend is not None:
        target = getattr(mode, 'context', None) or mode
        owner = backend.drawing_pass(target)
        make = getattr(owner, 'skin_palette', None)
        palette: Optional[RangedPalette] = make() if make is not None else None
        return palette
    return palette_for(mode)
