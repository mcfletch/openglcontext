"""The motion of the shapes that move on their own, on a render device.

A frame resolved over time (``quality.temporalAA``) moves each pixel's history by the camera's motion. A shape that
moves on its own needs its own: where its surface point projects now, less where it projected in the frame before. The
G-buffer has no room for it (its six attachments take the 32 bytes a sample a device guarantees, and a seventh makes
36), so the motion is a pass of its own, drawn after the colour passes:

- :class:`ShapeHistory` keeps each shape's world transform and pose from one resolved frame to the next, by a token on
  the shape's path, with the camera's model-view and projection of the frame before. A shape whose transform or pose
  changed has moved; the rest are carried by the camera, which the resolve's own reprojection already follows.
- The pass draws the opaque lit draws that moved, into a texture of the scene's size (:class:`MotionTexture`), against
  the depth the colour passes left held read-only and tested for equality. A draw of one shape is drawn alone; an
  instanced draw (a crowd, a shape of placements, shapes that draw alike) is drawn whole, with the model-view each
  instance had (:func:`instance_matrices`). The vertex entries ``vertex_motion*`` of ``shaders/slang/pbr_lit.slang``
  place the vertex's own position by the matrices of the frame before, and by the joint palette of the frame before for
  a skinned draw (:class:`~OpenGLContext.passes.device.jointpalette.SkinPalette` keeps it), and the fragment entries
  write the shift in normalised device coordinates in red and green and 1 in alpha.
- ``shaders/slang/taa_resolve.slang`` reads the texture at the nearest depth of each pixel's neighbourhood; where its
  alpha is 1 the history is found by that motion in place of the camera's.

A draw of the triangles' edges or corners (the ``wireframe`` and ``point`` shadings) is drawn as one instance whose
vertices are the mesh's, six to a triangle for lines and three for points, so that its place in the table is its
instance index.

A draw with no motion of its own is left out: an octahedral impostor and water are moved by the camera.
"""
from __future__ import annotations

from collections.abc import Sequence
import operator
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.device import gbuffertargets, framescene
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, ShaderStages, Texture, TextureFormat,
    TextureUsage)

__all__ = ['FORMAT', 'ENTRY', 'INSTANCED_ENTRY', 'SHIFT_ENTRY', 'CONSTANTS', 'DEPTH', 'FRAME_BINDINGS', 'MATRIX_BYTES',
           'MotionBuffers', 'MotionTexture', 'Moved', 'Movers',
           'ShapeHistory',
           'entries', 'instance_bytes', 'instance_matrices', 'table', 'token_of', 'unsupported_reason']

#: The format of the motion texture: the shift in x and y, 0, and 1 where a draw wrote it.
FORMAT = TextureFormat.RGBA16_FLOAT

#: The fragment entries of ``pbr_lit.slang`` the pass draws with, and the pipeline constant that skips the lights in its
#: pipelines.
ENTRY = 'fragment_motion'
INSTANCED_ENTRY = 'fragment_instanced_motion'
#: The fragment entry of a draw none of whose fragments is discarded, which writes the shift and does not shade.
SHIFT_ENTRY = 'fragment_motion_shift'
CONSTANTS = dict(gbuffertargets.CONSTANTS)

#: The pass's depth state: equal to what the colour passes left.
DEPTH = gbuffertargets.DEPTH

#: What the pass's pipelines read beside the frame block, in the frame's bind group: the table of :func:`table`, the
#: joint palette of the frame before and the model-view each instance of an instanced draw had.
FRAME_BINDINGS = (
    BindingLayout(1, BindingKind.STORAGE, ShaderStages.GRAPHICS),
    BindingLayout(2, BindingKind.STORAGE, ShaderStages.VERTEX),
    BindingLayout(3, BindingKind.STORAGE, ShaderStages.VERTEX),
)


def entries(instanced: bool, skinned: bool, mapped: bool, wire: Optional[str] = None,
            discards: bool = True) -> tuple[str, str]:
    """The vertex and fragment entries of ``pbr_lit.slang`` the pass draws a draw with.

    An instanced draw reads its records, a skinned one is posed, a mapped one has tangents and a second coordinate set,
    and a draw of the triangles' edges or corners (``wire`` is ``'line'`` or ``'point'``) fetches its vertices from the
    mesh's storage.  A draw that may discard a fragment shades it as the lit draw does, to discard where that does; one
    that ``discards`` nothing writes the shift alone.
    """
    if wire is not None:
        return 'vertex_motion_wire_' + ('skinned_' if skinned else '') + wire + 's', ENTRY
    vertex = (
        'vertex_motion'
        + ('_skinned' if skinned else '')
        + ('_instanced' if instanced else '')
        + ('_mapped' if mapped and not skinned else '')
    )
    return vertex, SHIFT_ENTRY if not discards else INSTANCED_ENTRY if instanced else ENTRY


def unsupported_reason(device: Device) -> Optional[str]:
    """Why ``device`` cannot draw the motion pass, or None where it can."""
    if not device.can_render_to(FORMAT):
        return 'the device cannot render to %s' % (FORMAT.value,)
    return None


def table(clip: Any, clip_before: Any, model_views: Any) -> bytes:
    """The bytes ``motion_table`` of ``pbr_lit.slang`` reads: this frame's projection and the frame before's, in
    WebGPU's clip space, then each moved draw's previous model-view.
    """
    return (framescene.matrix_bytes(clip) + framescene.matrix_bytes(clip_before)
            + b''.join(framescene.matrix_bytes(each) for each in model_views))


#: Bytes of one matrix in the tables the pass reads: 4 by 4 floats.
MATRIX_BYTES = 64
#: How many times its own size, at least one unit, a shape may move in a frame and still be moving; farther than that it
#: was placed there.
TELEPORT_SIZES = 16.0


class MotionBuffers:
    """The storage buffers the motion pass reads beside the frame block: the table of :func:`table`, the joint palette
    as the frame before left it, and the model-view each instance had.

    The pass binds the three as ``motion_table``, ``previous_palette`` and ``instance_before`` of ``pbr_lit.slang``. A
    palette or an instance table that nothing has made is bound as a spare matrix, which no draw reads.

    The previous palette is a copy of the device's :class:`~OpenGLContext.passes.device.jointpalette.SkinPalette` made
    at the end of each frame drawn over time (:meth:`keep`). Where the palette's ranges have been given out or back or
    its buffer made again since that copy, the copy holds other figures' joints, so :meth:`prepare` copies the present
    palette first and the figures show the motion of their transform alone for that frame.
    """

    def __init__(self, device: Device) -> None:
        self._device = device
        self._spare = device.create_buffer(BufferUsage.STORAGE, size=MATRIX_BYTES)
        self._table: Optional[Buffer] = None
        self._palette: Optional[Buffer] = None
        self._instances: Optional[Buffer] = None
        #: The ``(stamp, generation)`` of the palette as it was when it was last copied; None where no copy is held.
        self._kept: Optional[tuple[int, int]] = None

    def forget(self) -> None:
        """Hold no copy of the palette: a frame not drawn over time leaves the next one nothing to compare with."""
        self._kept = None

    def bound(self) -> tuple[Buffer, Buffer, Buffer]:
        """The buffers as the frame group binds them: a bind group made over them is valid while these are the same
        objects.
        """
        spare = self._spare
        return self._table or spare, self._palette or spare, self._instances or spare

    def bindings(self) -> list[BufferBinding]:
        """The bindings of the frame group beside the frame block."""
        return [BufferBinding(layout.index, held) for layout, held in zip(FRAME_BINDINGS, self.bound(), strict=True)]

    def write_table(self, data: bytes) -> None:
        """Write the table of :func:`table`."""
        self._table = self._grown(self._table, len(data))
        self._table.write(data)

    def write_instances(self, spans: Sequence[tuple[int, bytes]]) -> None:
        """Write each ``(first instance, matrices)`` span of :func:`instance_bytes` at its place in the table, which is
        large enough for the last.

        A span that starts where the one before it ends is written with it: a write is a staged copy.
        """
        if not spans:
            return
        self._instances = self._grown(self._instances, max(first * MATRIX_BYTES + len(data) for first, data in spans))
        at, joined = spans[0][0], [spans[0][1]]
        end = at * MATRIX_BYTES + len(spans[0][1])
        for first, data in spans[1:]:
            if first * MATRIX_BYTES == end:
                joined.append(data)
            else:
                self._instances.write(b''.join(joined) if len(joined) > 1 else joined[0], at * MATRIX_BYTES)
                at, joined = first, [data]
            end = first * MATRIX_BYTES + len(data)
        self._instances.write(b''.join(joined) if len(joined) > 1 else joined[0], at * MATRIX_BYTES)

    def prepare(self, frame: Frame, palette: Any) -> None:
        """Make the previous palette hold the joints of the figures about to be drawn: copy ``palette`` where the copy
        held is not of these ranges.
        """
        if palette is None:
            return
        if self._palette is None or self._kept != (palette.stamp, palette.generation):
            self._copy(frame, palette)

    def keep(self, frame: Frame, palette: Any) -> None:
        """Copy ``palette`` as the frame leaves it, after the passes recorded so far, for the next frame's motion pass.
        """
        if palette is not None:
            self._copy(frame, palette)

    def _copy(self, frame: Frame, palette: Any) -> None:
        wanted = palette.buffer.size
        if self._palette is None or self._palette.size < wanted:
            self._palette = self._device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_DST, size=wanted)
        used = palette.used * MATRIX_BYTES
        if used:
            frame.copy_buffer(palette.buffer, self._palette, used)
        self._kept = (palette.stamp, palette.generation)

    def _grown(self, held: Optional[Buffer], size: int) -> Buffer:
        if held is not None and held.size >= size:
            return held
        return self._device.create_buffer(BufferUsage.STORAGE, size=max(size, 2 * (held.size if held else 0),
                                                                        MATRIX_BYTES))


class MotionTexture:
    """The texture the motion pass draws into, ``size`` pixels across and high."""

    def __init__(self, device: Device, size: tuple[int, int]) -> None:
        self.size = size
        self.texture: Texture = device.create_texture(*size, FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED
                                                      | TextureUsage.COPY_SRC)


def token_of(path: Any) -> object:
    """The object that stands for ``path`` from one frame to the next, made at the first call.

    A path is a list, which cannot key a table, and a frame's paths are those of the scene, kept as long as the scene
    is.
    """
    token = getattr(path, '_motion_token', None)
    if token is None:
        token = object()
        path._motion_token = token
    return token


class Moved(NamedTuple):
    """The draws of a frame that moved on their own since the frame before."""

    #: The places of those draws in the list the frame was asked about.
    rows: list[int]
    #: The model-view each had in the frame before, ``(n, 4, 4)``.
    model_views: np.ndarray
    #: The unjittered projection of the frame before.
    projection: np.ndarray
    #: For every row asked about: whether it moved.
    changed: np.ndarray = np.zeros(0, dtype=bool)
    #: For every row asked about: the world transform it had a frame ago, its present one where it was not drawn then,
    #: ``(rows, 4, 4)``.
    then: np.ndarray = np.zeros((0, 4, 4))
    #: The camera's model-view of the frame before; None where there is none.
    camera: Optional[np.ndarray] = None


class Movers:
    """The shapes an instanced draw stands for, in the order of its instances' records.

    ``tokens``, ``worlds`` (``(n, 4, 4)``) and ``poses`` are one entry for each shape, as :meth:`ShapeHistory.step`
    takes them. ``placements`` has, for each shape, the matrices of the instances it stands for (a shape of placements),
    or None for a shape that is one instance; None for no shape having any.
    """

    def __init__(self, tokens: Sequence[object], worlds: np.ndarray, poses: Sequence[object],
                 placements: Optional[Sequence[Optional[np.ndarray]]] = None) -> None:
        self.tokens = tokens
        self.worlds = worlds
        self.poses = poses
        self.placements = placements

    def __len__(self) -> int:
        """The instances the shapes make."""
        if self.placements is None:
            return len(self.tokens)
        return sum(1 if each is None else len(each) for each in self.placements)


def instance_matrices(movers: Movers, then: np.ndarray, camera: Any) -> np.ndarray:
    """The model-view each instance of ``movers`` had a frame ago, ``(instances, 4, 4)``.

    ``then`` is each shape's world transform of the frame before and ``camera`` that frame's model-view. A placement is
    a local matrix applied before the shape's own model-view.
    """
    base: np.ndarray = np.matmul(then, np.asarray(camera, dtype=np.float64))
    if movers.placements is None:
        return base
    return np.concatenate([base[row:row + 1] if each is None
                           else np.matmul(np.asarray(each, dtype=np.float64).reshape(-1, 4, 4), base[row])
                           for row, each in enumerate(movers.placements)])


def instance_bytes(movers: Movers, then: np.ndarray, camera: Any) -> bytes:
    """:func:`instance_matrices` as the bytes ``instance_before`` of ``pbr_lit.slang`` reads."""
    return framescene.matrix_bytes(instance_matrices(movers, then, camera))


class ShapeHistory:
    """Each shape's world transform, pose and the camera of the frame before the one being planned."""

    def __init__(self) -> None:
        self._tokens: list[object] = []
        self._worlds: np.ndarray = np.zeros((0, 4, 4))
        self._poses: list[object] = []
        self._camera: Optional[tuple[np.ndarray, np.ndarray]] = None

    def forget(self) -> None:
        """Drop what the frame before held: the next frame has nothing to compare with."""
        self._tokens = []
        self._worlds = np.zeros((0, 4, 4))
        self._poses = []
        self._camera = None

    def step(self, tokens: list[object], worlds: Any, model_view: Any, projection: Any,
             poses: Optional[Sequence[object]] = None) -> Moved:
        """The draws whose ``worlds`` or ``poses`` differ from the ones their ``tokens`` had a frame ago, and what the
        frame is kept as for the next.

        ``model_view`` and ``projection`` are the camera's of this frame, the projection without a jitter. A pose is any
        value that is the same while the shape's pose is (a skinned mesh's ``skin_version``), None for a shape that has
        none. A token not seen in the frame before has not moved; nor has any draw in the first frame.
        """
        current = np.asarray(worlds, dtype=np.float64).reshape(-1, 4, 4)
        count = len(current)
        stamps: list[object] = [None] * count if poses is None else list(poses)
        camera, before, held, held_stamps = self._camera, self._tokens, self._worlds, self._poses
        self._tokens, self._worlds, self._poses = list(tokens), current, stamps
        self._camera = (np.asarray(model_view, dtype=np.float64), np.asarray(projection, dtype=np.float64))
        none = Moved([], np.zeros((0, 4, 4)), np.identity(4) if camera is None else camera[1],
                     camera=None if camera is None else camera[0])
        if camera is None or not count or not before:
            return none
        if len(before) == count and before == tokens:
            # The same shapes in the same order, which is nearly every frame: the rows are those of the frame before.
            then = held
            changed = np.any(held != current, axis=(1, 2))
            if stamps != held_stamps:
                changed |= np.fromiter(map(operator.ne, stamps, held_stamps), dtype=bool, count=count)
        else:
            found = self._previous_of(tokens, before)
            if found is None:
                return none
            now, then_rows = found
            then = current.copy()
            then[now] = held[then_rows]
            changed = np.zeros(count, dtype=bool)
            changed[now] = (np.any(then[now] != current[now], axis=(1, 2))
                            | np.fromiter((stamps[a] != held_stamps[b]
                                           for a, b in zip(now.tolist(), then_rows.tolist(), strict=True)),
                                          dtype=bool, count=len(now)))
        # A shape put farther from where it was than it ever travels in a frame was placed, not moved: it has no motion
        # to blur or resolve along.
        jump = np.linalg.norm(current[:, 3, :3] - then[:, 3, :3], axis=1)
        reach = TELEPORT_SIZES * np.maximum(np.linalg.norm(current[:, :3, :3], axis=2).max(axis=1), 1.0)
        placed = jump > reach
        if placed.any():
            changed = changed & ~placed
            then = np.where(placed[:, None, None], current, then)
        rows = np.flatnonzero(changed)
        return Moved([int(row) for row in rows], np.matmul(then[rows], camera[0]), camera[1], changed, then, camera[0])

    @staticmethod
    def _previous_of(tokens: list[object], before: list[object]) -> Optional[tuple[np.ndarray, np.ndarray]]:
        """The rows of this frame's draws that were drawn in the frame before and the rows they were drawn at; None
        where none were.
        """
        index = {token: row for row, token in enumerate(before)}
        pairs = [(row, index[token]) for row, token in enumerate(tokens) if token in index]
        if not pairs:
            return None
        return np.array([each[0] for each in pairs]), np.array([each[1] for each in pairs])
