"""What a few draws of a device frame have that the others do not: a LocalFog, ClipPlanes, a baked light, a fog depth
for each vertex the wave of water and the card of an octahedral impostor.

A lit draw carries an index into the frame's table of states in the second float of the object block's scope row
(``Object.scope.y``). The state at index 0 is all zeros, which is what a draw with none of these reads.  A state is 16
vectors of four floats (``DrawState`` of ``shaders/slang/pbr_lit.slang``): the LocalFog's colour and density; its mode
plus one, whether the geometry has a FogCoordinate, how many planes clip the draw and whether the light grid lights it;
the grid's light at the object; and up to 8 planes in the object's own space, the water's wave (four vectors) and the
impostor's card (one).

The state is worked out with no device: :func:`pack_state` for one draw, :class:`StateTable` for the draws of a frame,
and :func:`grid_light` and :func:`carries_lightmap` for the baked light.  The GL pass's own scope rules
(:mod:`~OpenGLContext.passes.localfog`, :mod:`~OpenGLContext.passes.clipscope`) say which fog and planes reach a draw.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Optional

import numpy as np

__all__ = ['CARDS', 'CLIPS', 'MAX_PLANES', 'MIRRORS', 'READS_STATE', 'STATE_BYTES', 'STATE_FEATURES', 'StateTable',
           'WAVES', 'ZONES', 'card_row', 'carries_lightmap', 'fog_depths_of',
           'grid_light', 'pack_grid_states', 'pack_state', 'raised', 'shader_features', 'state_scope', 'wave_reach',
           'wave_rows']

#: Planes that clip one draw, the GL pass's own limit (``clipscope.MAX_PLANES``).
MAX_PLANES = 8

#: Bytes of one state: ``DrawState``'s 18 vectors.
STATE_BYTES = (5 + MAX_PLANES + 5) * 16

#: The state of a draw that has none.
NO_STATE = bytes(STATE_BYTES)

#: What a lit draw's fragment stage reads of its state, the bits of the shader's ``FEATURES`` constant (``FEATURE_*`` in
#: ``_lit_frame.slang``): the table entry (the LocalFog, the fog depths, the baked light), the planes that clip, the
#: zones' layers and the mirror's reflection. A pipeline is compiled for the union of what its draws read, so that a
#: draw with none pays for none of it.
READS_STATE = 1
CLIPS = 2
ZONES = 4
MIRRORS = 8
WAVES = 16
CARDS = 32
#: The bits of ``FEATURES`` that are state reads, as against the ``OMIT_*`` bits of ``materialextensions.OMISSIONS``,
#: which leave out parts of a material.
STATE_FEATURES = READS_STATE | CLIPS | ZONES | MIRRORS | WAVES | CARDS


def shader_features(index: int, clipped: bool, zoned: bool, mirrored: bool, waved: bool = False,
                    carded: bool = False) -> int:
    """The ``FEATURES`` of a draw whose state is at ``index`` of the table (0 for none), clipped by planes, in zones,
    reading a mirror, moved by a wave and drawn as an impostor's card.
    """
    if not index:
        return 0
    return (READS_STATE | (CLIPS if clipped else 0) | (ZONES if zoned else 0) | (MIRRORS if mirrored else 0)
            | (WAVES if waved else 0) | (CARDS if carded else 0))


#: How far above and below its level the swell stands, as a multiple of the style's ``amplitude``: four standard
#: deviations of the heights, which are half the amplitude.  Higher waves are rarer than one in ten thousand.
WAVE_REACH = 2.0


def wave_reach(geometry: Any) -> float:
    """How far above and below its sheet the wave of a water ``geometry`` moves it, in the geometry's own units; 0 for a
    geometry that is not water.
    """
    style = getattr(geometry, 'waveStyle', None)
    return float(style.amplitude) * WAVE_REACH if style else 0.0


def raised(corners: Any, reach: float) -> np.ndarray:
    """The ``(8, 3)`` or ``(8, 4)`` ``corners`` of a box, in the order
    :func:`~OpenGLContext.passes.device.framescene.box_corners` makes them, with the four on its upper face raised by
    ``reach`` and the four on its lower face lowered by it."""
    found = np.array(corners, dtype=np.float64)
    upper = (np.arange(len(found)) // 2) % 2 == 1
    found[:, 1] += np.where(upper, reach, -reach)
    return found


def card_row(material: Any, width: int) -> Optional[np.ndarray]:
    """The vector that draws a shape of ``material`` as an octahedral impostor's card, or None for a material that is
    not one.

    The views along a side of the atlas, 1 for the upper hemisphere only, and half a texel of an atlas ``width`` texels
    across: a view's tile is read from that far inside its edge, so the filter does not reach the view next door.
    """
    views = int(getattr(material, 'octahedralViews', 0) or 0)
    if views <= 0:
        return None
    return np.array([views, 1.0 if getattr(material, 'octahedralHemi', True) else 0.0, 0.5 / max(float(width), 1.0),
                     0.0], dtype=np.float32)


def wave_rows(geometry: Any) -> Optional[np.ndarray]:
    """The four vectors of the wave a water ``geometry`` is moved by, or None for a geometry that is not water.

    Amplitude, wavelength, speed and steepness; then the ripple's scale, the flow in x and z and the time the geometry's
    ``wave_time`` says; then the seed, the spread of the swell's headings, the crest and the wind's heading; then the
    metres between the vertices of the mesh, as ``PBRShaderProgram.set_wave`` sets the uniforms of the same names.
    """
    style = getattr(geometry, 'waveStyle', None)
    if not style:
        return None
    return np.array([(style.amplitude, style.wavelength, style.speed, style.steepness),
                     (style.ripple, style.flow[0], style.flow[1], float(getattr(geometry, 'wave_time', 0.0) or 0.0)),
                     (style.seed, style.spread, style.crest, style.wind),
                     (float(getattr(geometry, 'wave_spacing', 0.0) or 0.0), 0.0, 0.0, 0.0)], dtype=np.float32)


#: Where a ``DrawState``'s place in the table of zone states is: the fourth value of its fifth vector.
_ZONE_AT = 4 * 16 + 12


def pack_state(fog: Optional[tuple[int, float, tuple[float, float, float]]] = None, fog_depths: bool = False,
               planes: Any = None, grid: Optional[tuple[Any, Any, Any]] = None, zone: int = 0, mirror: int = 0,
               wave: Optional[np.ndarray] = None, card: Optional[np.ndarray] = None) -> bytes:
    """The state of a draw as the bytes of a ``DrawState``.

    ``fog`` is a LocalFog's ``(mode, density, colour)`` as :meth:`~OpenGLContext.scenegraph.fog.FogCurve.fogParameters`
    answers it; ``fog_depths`` is whether the geometry has a FogCoordinate; ``planes`` the ``(n, 4)`` planes in the
    object's space that clip it, at most :data:`MAX_PLANES` of them; ``grid`` the ``(ambient, directional, direction)``
    of the light grid at the object; ``zone`` the index of the zones that reach it in the table of zone states
    (:mod:`~OpenGLContext.passes.device.framezones`) and ``mirror`` the index of the reflection it reads in the table of
    mirror states (:mod:`~OpenGLContext.passes.device.mirroratlas`), 0 for none.  ``wave`` is the four vectors
    :func:`wave_rows` makes and ``card`` the vector :func:`card_row` makes, in the last five rows.
    """
    block = np.zeros((5 + MAX_PLANES + 5, 4), dtype=np.float32)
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
    if wave is not None:
        block[5 + MAX_PLANES:9 + MAX_PLANES] = wave
    if card is not None:
        block[9 + MAX_PLANES] = card
    return block.tobytes()


def pack_grid_states(ambient: np.ndarray, directional: np.ndarray, direction: np.ndarray) -> list[bytes]:
    """The states of draws that have a light grid's light and nothing else, one for each row of the ``(n, 3)`` arrays;
    each is what :func:`pack_state` makes.
    """
    blocks = np.zeros((len(ambient), 5 + MAX_PLANES + 5, 4), dtype=np.float32)
    blocks[:, 1, 3] = 1.0
    blocks[:, 2, :3] = ambient
    blocks[:, 3, :3] = directional
    blocks[:, 4, :3] = direction
    data = blocks.tobytes()
    return [data[at:at + STATE_BYTES] for at in range(0, len(data), STATE_BYTES)]


def state_scope(tail: bytes, index: int, tabled: bool = False) -> bytes:
    """``tail``, the material half of an object block, with ``index`` as the draw's place in the table of states.

    The place is the scope row's second float. A draw whose maps are in the table of textures (``tabled``) has the row
    of its maps there (:func:`~OpenGLContext.passes.device.maptables.with_row`), and the place in the first float, the
    lights it is outside the scope of in any other draw.
    """
    if not index:
        return tail
    if tabled:
        return tail[:-16] + np.array([float(index)], dtype=np.float32).tobytes() + tail[-12:]
    return tail[:-12] + np.array([float(index)], dtype=np.float32).tobytes() + tail[-8:]


class StateTable:
    """The states of a frame's draws, each distinct one once, with the empty state, ``size`` bytes of zeros, at index 0.

    A row taken with :meth:`hold` keeps its index and what was written to it from frame to frame, and no draw's state is
    found in it.
    """

    def __init__(self, size: int = STATE_BYTES) -> None:
        self._empty = bytes(size)
        #: The rows kept from frame to frame, and the rows below the last of them that are not in use.
        self._held: set[int] = set()
        self._spare: list[int] = []
        self._index: dict[bytes, int] = {self._empty: 0}
        self._blocks: list[bytes] = [self._empty]

    def __len__(self) -> int:
        return len(self._blocks)

    def reset(self) -> None:
        """Forget every state but the rows held, as a frame begins."""
        self._index = {self._empty: 0}
        if not self._held:
            self._blocks, self._spare = [self._empty], []
            return
        held, blocks = self._held, self._blocks
        self._blocks = [blocks[at] if at in held else self._empty for at in range(max(held) + 1)]
        self._spare = [at for at in range(len(self._blocks) - 1, 0, -1) if at not in held]

    def _row(self, block: bytes) -> int:
        """The index of a row not in use, given ``block``."""
        if self._spare:
            index = self._spare.pop()
            self._blocks[index] = block
        else:
            index = len(self._blocks)
            self._blocks.append(block)
        return index

    def hold(self) -> int:
        """The index of a row of zeros that stays until :meth:`drop` or :meth:`release`, for :meth:`write` to fill."""
        index = self._row(self._empty)
        self._held.add(index)
        return index

    def write(self, rows: Iterable[int], blocks: Iterable[bytes]) -> None:
        """Give each of ``rows``, which :meth:`hold` answered, its block of ``blocks``."""
        for index, block in zip(rows, blocks, strict=True):
            self._blocks[index] = block

    def drop(self, row: int) -> None:
        """Let the held ``row`` go as the next frame begins: a draw of this frame may read it."""
        self._held.discard(row)

    def release(self) -> None:
        """Let every held row go as the next frame begins."""
        self._held.clear()

    def add(self, block: bytes) -> int:
        """The index of ``block``, which a draw carries; the state is added where the table has not got it."""
        found = self._index.get(block)
        if found is None:
            found = self._index[block] = self._row(block)
        return found

    def data(self) -> bytes:
        """The table as the bytes of the storage buffer."""
        return b''.join(self._blocks)

    def zone_of(self, tail: bytes) -> int:
        """The place in the table of zone states that the draw of ``tail``, the material half of its object block,
        reads; 0 for none.
        """
        index = int(np.frombuffer(tail, np.float32, 1, len(tail) - 12)[0] + 0.5)
        return 0 if not index else int(np.frombuffer(self._blocks[index], np.float32, 1, _ZONE_AT)[0] + 0.5)


def carries_lightmap(shape: Any) -> bool:
    """Whether the shape's material brings baked light of its own, which the grid then leaves alone."""
    appearance = getattr(shape, 'appearance', None)
    material = getattr(appearance, 'material', None)
    textures = getattr(material, 'textures', None)
    return textures is not None and textures.get('lightmap') is not None


def grid_light(grid: Any, world: Any, bounds: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(ambient, directional, direction)`` of the baked ``grid`` at the middle of the shape ``bounds`` bounds, placed
    by ``world``.

    The middle of what is drawn and not the origin it hangs from, as the GL pass samples it.
    """
    centre = getattr(bounds, 'center', None)
    local = (0.0, 0.0, 0.0) if centre is None else tuple(float(value) for value in centre)
    point = np.dot(np.array(local + (1.0,), dtype=np.float64), np.asarray(world, dtype=np.float64))[:3]
    found: tuple[np.ndarray, np.ndarray, np.ndarray] = grid.sample(point)
    return found


def fog_depths_of(geometry: Any) -> Optional[np.ndarray]:
    """The FogCoordinate depth of each vertex ``geometry``'s ``meshArrays()`` has, or None where it has no
    FogCoordinate.
    """
    answer = getattr(geometry, 'fogDepths', None)
    return None if answer is None else answer()
