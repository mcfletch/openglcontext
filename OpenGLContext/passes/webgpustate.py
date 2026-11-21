"""What a few draws of a WebGPU frame have that the others do not: a LocalFog, ClipPlanes, a baked light and a fog depth for each vertex.

A lit draw carries an index into the frame's table of states in the second float of the object block's scope row (``Object.scope.y``).
The state at index 0 is all zeros, which is what a draw with none of these reads.  A state is 13 vectors of four floats
(``DrawState`` in ``shaders/pbr_lit.wgsl``): the LocalFog's colour and density; its mode plus one, whether the geometry has a
FogCoordinate, how many planes clip the draw and whether the light grid lights it; the grid's light at the object; and up to
8 planes in the object's own space.

The state is worked out with no device: :func:`pack_state` for one draw, :class:`StateTable` for the draws of a frame, and
:func:`grid_light` and :func:`carries_lightmap` for the baked light.  The GL pass's own scope rules
(:mod:`~OpenGLContext.passes.localfog`, :mod:`~OpenGLContext.passes.clipscope`) say which fog and planes reach a draw.
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np

__all__ = ['CLIPS', 'MAX_PLANES', 'MIRRORS', 'READS_STATE', 'STATE_BYTES', 'StateTable', 'ZONES', 'carries_lightmap', 'fog_depths_of', 'grid_light',
           'pack_state', 'shader_features', 'state_scope']

#: Planes that clip one draw, the GL pass's own limit (``clipscope.MAX_PLANES``).
MAX_PLANES = 8

#: Bytes of one state: ``DrawState``'s 13 vectors.
STATE_BYTES = (5 + MAX_PLANES) * 16

#: The state of a draw that has none.
NO_STATE = bytes(STATE_BYTES)

#: What a lit draw's fragment stage reads of its state, the bits of the shader's ``FEATURES`` constant (``FEATURE_*`` in ``pbr_lit.wgsl``):
#: the table entry (the LocalFog, the fog depths, the baked light), the planes that clip, the zones' layers and the mirror's reflection.
#: A pipeline is compiled for the union of what its draws read, so that a draw with none pays for none of it.
READS_STATE = 1
CLIPS = 2
ZONES = 4
MIRRORS = 8


def shader_features(index: int, clipped: bool, zoned: bool, mirrored: bool) -> int:
    """The ``FEATURES`` of a draw whose state is at ``index`` of the table (0 for none), clipped by planes, in zones and reading a mirror."""
    if not index:
        return 0
    return (READS_STATE | (CLIPS if clipped else 0) | (ZONES if zoned else 0) | (MIRRORS if mirrored else 0))


def pack_state(fog: Optional[tuple[int, float, tuple[float, float, float]]] = None, fog_depths: bool = False,
               planes: Any = None, grid: Optional[tuple[Any, Any, Any]] = None, zone: int = 0, mirror: int = 0) -> bytes:
    """The state of a draw as the bytes of a ``DrawState``.

    ``fog`` is a LocalFog's ``(mode, density, colour)`` as :meth:`~OpenGLContext.scenegraph.fog.FogCurve.fogParameters` answers
    it; ``fog_depths`` is whether the geometry has a FogCoordinate; ``planes`` the ``(n, 4)`` planes in the object's space that
    clip it, at most :data:`MAX_PLANES` of them; ``grid`` the ``(ambient, directional, direction)`` of the light grid at the object;
    ``zone`` the index of the zones that reach it in the table of zone states (:mod:`~OpenGLContext.passes.webgpuzones`) and ``mirror`` the
    index of the reflection it reads in the table of mirror states (:mod:`~OpenGLContext.passes.webgpumirrors`), 0 for none.
    """
    block = np.zeros((5 + MAX_PLANES, 4), dtype=np.float32)
    if fog is not None:
        mode, density, colour = fog
        block[0] = (*colour[:3], density)
        block[1, 0] = float(mode) + 1.0
    block[1, 1] = 1.0 if fog_depths else 0.0
    if planes is not None and len(planes):
        kept = np.asarray(planes, dtype=np.float32).reshape(-1, 4)[:MAX_PLANES]
        block[1, 2] = float(len(kept))
        block[5:5 + len(kept)] = kept
    if grid is not None:
        ambient, directional, direction = grid
        block[1, 3] = 1.0
        block[2, :3] = ambient
        block[3, :3] = directional
        block[4, :3] = direction
    block[4, 3] = float(zone)
    block[2, 3] = float(mirror)
    return block.tobytes()


def state_scope(tail: bytes, index: int) -> bytes:
    """``tail``, the material half of an object block, with ``index`` as the draw's place in the table of states."""
    if not index:
        return tail
    return tail[:-12] + np.array([float(index)], dtype=np.float32).tobytes() + tail[-8:]


class StateTable:
    """The states of a frame's draws, each distinct one once, with the empty state, ``size`` bytes of zeros, at index 0."""

    def __init__(self, size: int = STATE_BYTES) -> None:
        self._empty = bytes(size)
        self._index: dict[bytes, int] = {self._empty: 0}
        self._blocks: list[bytes] = [self._empty]

    def __len__(self) -> int:
        return len(self._blocks)

    def reset(self) -> None:
        """Forget every state, as a frame begins."""
        self._index = {self._empty: 0}
        self._blocks = [self._empty]

    def add(self, block: bytes) -> int:
        """The index of ``block``, which a draw carries; the state is added where the table has not got it."""
        found = self._index.get(block)
        if found is None:
            found = self._index[block] = len(self._blocks)
            self._blocks.append(block)
        return found

    def data(self) -> bytes:
        """The table as the bytes of the storage buffer."""
        return b''.join(self._blocks)


def carries_lightmap(shape: Any) -> bool:
    """Whether the shape's material brings baked light of its own, which the grid then leaves alone."""
    appearance = getattr(shape, 'appearance', None)
    material = getattr(appearance, 'material', None)
    textures = getattr(material, 'textures', None)
    return textures is not None and textures.get('lightmap') is not None


def grid_light(grid: Any, world: Any, bounds: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(ambient, directional, direction)`` of the baked ``grid`` at the middle of the shape ``bounds`` bounds, placed by ``world``.

    The middle of what is drawn and not the origin it hangs from, as the GL pass samples it.
    """
    centre = getattr(bounds, 'center', None)
    local = (0.0, 0.0, 0.0) if centre is None else tuple(float(value) for value in centre)
    point = np.dot(np.array(local + (1.0,), dtype=np.float64), np.asarray(world, dtype=np.float64))[:3]
    found: tuple[np.ndarray, np.ndarray, np.ndarray] = grid.sample(point)
    return found


def fog_depths_of(geometry: Any) -> Optional[np.ndarray]:
    """The FogCoordinate depth of each vertex ``geometry``'s ``meshArrays()`` has, or None where it has no FogCoordinate."""
    answer = getattr(geometry, 'fogDepths', None)
    return None if answer is None else answer()
