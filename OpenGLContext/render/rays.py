"""Geometry placed in the world for shaders to trace rays against.

A device with :attr:`~OpenGLContext.render.device.Device.ray_queries` makes a :class:`RayScene`
(:meth:`~OpenGLContext.render.device.Device.create_ray_scene`).  A caller gives it placements of triangles, and names it in a bind group
with an :class:`AccelerationBinding`.
"""
from __future__ import annotations

import abc
import weakref
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

import numpy as np

from OpenGLContext.render.device import DeviceUnavailable

if TYPE_CHECKING:
    from OpenGLContext.render.device import Buffer

__all__ = ['AccelerationBinding', 'JoinedRayGeometry', 'PosedRayGeometry', 'RayBlock', 'RayColumns', 'RayGeometry', 'RayPlacement', 'RayScene']


@dataclass(frozen=True, eq=False)
class RayGeometry:
    """Triangles rays can meet: ``(N, 3)`` positions and ``(T, 3)`` indices, in their own frame.

    A device builds what it traces them with once, and keeps it while this object is.
    """

    positions: np.ndarray
    indices: np.ndarray

    def __post_init__(self) -> None:
        object.__setattr__(self, 'positions', np.ascontiguousarray(self.positions, dtype=np.float32).reshape(-1, 3))
        object.__setattr__(self, 'indices', np.ascontiguousarray(self.indices, dtype=np.uint32).reshape(-1, 3))
        if not len(self.indices):
            raise ValueError('a geometry has at least one triangle')
        if int(self.indices.max()) >= len(self.positions):
            raise ValueError('an index of the geometry names no position')


@dataclass(frozen=True, eq=False)
class PosedRayGeometry(RayGeometry):
    """Triangles whose positions the device writes: ``indices`` into the positions of three floats that ``vertices`` holds from position ``first``.

    ``vertices`` is a buffer of :meth:`RayScene.posed_buffer`, which a compute pass writes (a skinned figure's pose); ``positions`` are
    the positions at rest, which say how many there are.  A scene builds the structure of the geometry from what the buffer holds when it is
    first placed, and :meth:`RayScene.refit` makes it again over what the buffer holds then.
    """

    vertices: Buffer = field(kw_only=True)
    first: int = field(default=0, kw_only=True)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.first < 0:
            raise ValueError('the first position of a posed geometry is at least 0, not %d' % (self.first,))
        held = self.vertices.size // 12
        if self.first + len(self.positions) > held:
            raise ValueError('a buffer that holds %d positions has none past %d for %d from %d' % (held, held - 1, len(self.positions), self.first))


class JoinedRayGeometry:
    """Two :class:`RayGeometry` or more, in one frame, that a device builds one structure over and one placement places.

    Rays meet it faster than the same parts placed one by one where the parts overlap.  A shader tells which part a ray met by the
    geometry index of the hit, the part's place in ``parts``; the primitive index counts the triangles of that part.
    """

    __slots__ = ('parts', '__weakref__')

    def __init__(self, parts: Sequence[RayGeometry]) -> None:
        found = tuple(parts)
        if len(found) < 2:
            raise ValueError('a joined geometry has two parts or more')
        if any(isinstance(part, PosedRayGeometry) for part in found):
            raise ValueError('a posed geometry is placed by itself')
        self.parts = found


@dataclass(frozen=True, eq=False)
class RayPlacement:
    """A :class:`RayGeometry` or :class:`JoinedRayGeometry` placed in the world by the row-vector 4x4 ``transform``.

    ``data`` (24 bits) is what a shader reads of the placement a ray hits. ``mask`` (8 bits) says which rays meet it:
    those whose own mask shares a bit with it.  A ``masked`` placement is not opaque: a ray query offers each of its triangles
    as a candidate, which the shader commits or passes over (an alpha-tested leaf card); any other placement is opaque and its
    triangles commit as they are met.
    """

    geometry: RayGeometry | JoinedRayGeometry
    transform: np.ndarray
    data: int = 0
    mask: int = 0xFF
    masked: bool = False

    def __post_init__(self) -> None:
        if not 0 <= self.data < 1 << 24:
            raise ValueError('the data of a placement is 24 bits, not %d' % (self.data,))
        if not 0 <= self.mask <= 0xFF:
            raise ValueError('the mask of a placement is 8 bits, not %d' % (self.mask,))


class RayBlock:
    """Placements that a scene keeps what it made of while it is given the same block again.

    A caller whose scene is mostly placements that do not change from frame to frame makes one block of them, and gives it to
    :meth:`RayScene.set` beside the few that do.  Where some of them arrive or leave, :meth:`extended` makes the block that follows
    from this one, and a scene that holds what it made of this one makes only what arrived.
    """

    __slots__ = ('added', 'parent', 'placements', 'removed', '__weakref__')

    def __init__(self, placements: Sequence[RayPlacement]) -> None:
        self.placements = tuple(placements)
        #: The block this one was extended from, held weakly, and the placements it adds to that block's and takes from them; None and empty for a
        #: block made whole.
        self.parent: Optional[weakref.ref[RayBlock]] = None
        self.added: tuple[RayPlacement, ...] = ()
        self.removed: tuple[RayPlacement, ...] = ()

    def __len__(self) -> int:
        return len(self.placements)

    def extended(self, added: Sequence[RayPlacement], removed: Sequence[RayPlacement]) -> RayBlock:
        """The block of this block's placements but ``removed``, with ``added`` after them.

        ``removed`` are placements of this block, by identity; ``ValueError`` where one is not.
        """
        held = dict.fromkeys(self.placements)
        for each in removed:
            if each not in held:
                raise ValueError('a placement removed from a block is one of its placements')
            del held[each]
        made = RayBlock([*held, *added])
        made.parent, made.added, made.removed = weakref.ref(self), tuple(added), tuple(removed)
        return made


class RayColumns:
    """Placements whose geometry, mask and data stay while their places are written in place, one 4x4 row-vector transform each.

    A caller whose scene holds placements that move every frame (a swaying tree, a car) makes one set of columns for as long as the placements
    stay as they are and writes the places of the frame with :meth:`place`, which names whether any differs from the places it holds.  A scene
    given the columns by :meth:`RayScene.set` writes the instance records of the placements from the arrays, with no object made for any of them.
    """

    __slots__ = ('data', 'geometries', 'masked', 'masks', 'transforms', 'version', '__weakref__')

    def __init__(self, geometries: Sequence[RayGeometry | JoinedRayGeometry], masks: Sequence[int] | np.ndarray, data: Sequence[int] | np.ndarray,
                 masked: Sequence[bool] | np.ndarray | None = None) -> None:
        count = len(geometries)
        if len(masks) != count or len(data) != count or (masked is not None and len(masked) != count):
            raise ValueError('every placement has one geometry, one mask, one datum and one masked flag')
        self.geometries = tuple(geometries)
        self.masks = np.asarray(masks, dtype=np.int64)
        self.data = np.asarray(data, dtype=np.int64)
        if count and (self.data.min() < 0 or self.data.max() >= 1 << 24):
            raise ValueError('the data of a placement is 24 bits')
        if count and (self.masks.min() < 0 or self.masks.max() > 0xFF):
            raise ValueError('the mask of a placement is 8 bits')
        self.masked = np.zeros(count, dtype=bool) if masked is None else np.asarray(masked, dtype=bool)
        #: The places written last, ``(n, 4, 4)`` float32 (each one the identity before it is written), and how many writes changed them.
        self.transforms = np.tile(np.eye(4, dtype=np.float32), (count, 1, 1))
        self.version = 0

    def __len__(self) -> int:
        return len(self.geometries)

    def place(self, transforms: np.ndarray) -> bool:
        """Write the places of the placements, ``(n, 4, 4)``; True where any differs from the places held."""
        found = np.asarray(transforms, dtype=np.float32).reshape(-1, 4, 4)
        if found.shape != self.transforms.shape:
            raise ValueError('there are %d placements and %d places' % (len(self), len(found)))
        if np.array_equal(found, self.transforms):
            return False
        self.transforms[...] = found
        self.version += 1
        return True


class RayScene(abc.ABC):
    """Geometry placed in the world, which shaders trace rays against through an :class:`AccelerationBinding`."""

    #: The seconds one :meth:`set` may spend making the structures of geometry that has none yet, counted from the first it makes; None for no limit.  A placement whose
    #: structure is not made in time is left out of the scene and counted in :attr:`pending`, and a later :meth:`set` makes it.
    build_seconds: Optional[float] = None
    #: How many placements of the last :meth:`set` were left out for want of their structures.
    pending = 0
    #: Counts the changes of what the scene holds, whether or not they make it another structure.
    version = 0

    def built(self, geometry: JoinedRayGeometry) -> bool:
        """Whether the structure of ``geometry`` is made, so that a :meth:`set` that places it makes none."""
        return False

    def prepare(self, geometries: Sequence[JoinedRayGeometry]) -> int:
        """Make the structures of ``geometries`` ahead of a :meth:`set` that places them, within :attr:`build_seconds`; how many are left to make.

        A scene that builds no joined geometry makes none.
        """
        return len(geometries)

    @abc.abstractmethod
    def set(self, placements: Sequence[RayPlacement], fixed: Optional[RayBlock] = None, moving: Optional[RayColumns] = None) -> bool:
        """Place the scene's geometry: those of ``fixed``, those of ``moving`` and then ``placements``; True where the scene is another structure than it was, after which bind groups naming the scene are made again.

        :attr:`version` counts every change of what the scene holds.  A ``fixed`` block :meth:`RayBlock.extended` from the block the scene was
        last set with may be placed by making only what it adds; the order of the instances of a scene is not part of what it holds.
        """

    def compact(self) -> int:
        """Copy the structures of geometry the scene has built into the room they need, where the device can say how much that is; how many were copied.

        The device is asked what room a structure needs after it is built, and answers once the work that builds it has run, so a structure is copied by a
        call some frames after the one that built it.  The scene holds the same geometry afterwards and :attr:`version` is as it was.
        """
        return 0

    def posed_buffer(self, count: int) -> Buffer:
        """A storage buffer of ``count`` positions of three floats, which a compute pass writes and :class:`PosedRayGeometry` is built from."""
        raise DeviceUnavailable('%s builds no posed geometry' % (type(self).__name__,))

    def refit(self, geometries: Sequence[PosedRayGeometry], rebuild: Sequence[PosedRayGeometry] = ()) -> None:
        """Make the structures of the posed ``geometries`` again over the positions their buffers hold now, keeping each one's tree of triangles,
        and build those of ``rebuild`` anew; the next :meth:`set` builds the scene over them, whatever it places.

        A geometry the scene has not placed is built by the :meth:`set` that places it.  The work runs ahead of the next frame, after what
        the device was given before it, so a compute pass submitted before this call has written the positions.
        """
        raise DeviceUnavailable('%s builds no posed geometry' % (type(self).__name__,))


@dataclass(frozen=True)
class AccelerationBinding:
    """A :class:`RayScene`, as it is set, in slot ``index`` of a bind group."""

    index: int
    scene: RayScene
