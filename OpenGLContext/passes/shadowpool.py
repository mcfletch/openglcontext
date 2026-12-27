"""The depth textures of one pass's shadow maps.

:class:`ShadowMaps` makes each texture when it is first asked for and releases them
together: the depth array that spot maps and directional cascades share, the array the
captures draw theirs into, and the cube maps of point lights, as one cube array where
the driver has them and one cube per slot where it does not.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Optional

from OpenGLContext.passes.shadowmap import ShadowMapArray, ShadowMapCube, ShadowMapCubeArray
from OpenGLContext.passes.shadowcaps import ShadowCapabilities

log = logging.getLogger(__name__)

__all__ = ('ShadowMaps',)


class ShadowMaps:
    """The shadow-map textures of one pass, made on first use."""

    #: Spot maps and directional cascades share one depth array.
    array: Optional[ShadowMapArray] = None
    #: The depth array the captures' spot maps and cascades are drawn into (:meth:`capturing`), while it is not in use.
    captures: Optional[ShadowMapArray] = None
    #: The frame's depth array while the captures' is in use.
    frames: Optional[ShadowMapArray] = None
    #: The layers the shared depth array is allocated with; 0 until the shadow pass says what its lights need.
    reserved: int = 0
    #: Point lights' cube maps, where the driver has cube-map arrays; else one for each slot in ``cubes``.
    cube_array: Optional[ShadowMapCubeArray] = None
    cubes: Optional[dict[int, ShadowMapCube]] = None
    _caps: Optional[ShadowCapabilities] = None

    def __init__(self, owner: Any) -> None:
        #: The pass, for its context, its program's limits and its map resolutions.
        self.owner = owner

    def capabilities(self) -> ShadowCapabilities:
        """What the driver can do with shadow maps, asked once."""
        if self._caps is None:
            self._caps = ShadowCapabilities.detect(getattr(self.owner, 'context', None))
        return self._caps

    @property
    def unallocated(self) -> bool:
        """Whether no map has been made, so their resolution can still be chosen."""
        return (self.array is None and self.captures is None and self.frames is None
                and self.cube_array is None and not self.cubes)

    def release(self) -> None:
        """Release every framebuffer and depth texture, with their context current. Idempotent."""
        held: list[Any] = []
        for pool in (self.array, self.captures, self.frames, self.cube_array):
            if pool is not None and all(pool is not other for other in held):
                held.append(pool)
        held.extend((self.cubes or {}).values())
        self.array = self.captures = self.frames = None
        self.cube_array = self.cubes = None
        self.reserved = 0
        for pool in held:
            try:
                pool.cleanup()
            except Exception as err:
                log.debug("shadow map cleanup failed: %s", err)

    def layers(self) -> int:
        """Layer count of the shared spot and cascade depth array: the layers the casting lights use, else every slot's block"""
        program = self.owner.shader_program
        full = int(program.MAX_SHADOW_LIGHTS * program.MAX_CASCADES)
        return min(self.reserved, full) if self.reserved else full

    def reserveLayers(self, needed: int) -> None:
        """Have the shared depth array hold at least ``needed`` layers

        A driver works over every layer of an array sampled after a pass drew into it, so the array holds
        the layers the casting lights use. It grows when a light that needs more is added, which makes the
        maps again, and is not made smaller.
        """
        self.reserved = max(self.reserved, needed)

    def shared(self) -> ShadowMapArray:
        """The single depth array holding every spot map and cascade.

        Spot slot ``s`` uses layer ``s*MAX_CASCADES``; directional slot ``s``
        cascade ``c`` uses layer ``s*MAX_CASCADES + c``.
        """
        if self.array is None:
            self.array = ShadowMapArray(self.owner.shadow_resolution, self.layers())
        return self.array

    @contextmanager
    def capturing(self) -> Iterator[Callable[[], bool]]:
        """Have :meth:`shared` answer the captures' own depth array until the block ends

        Yields a function answering whether the maps were released inside the block, in which case
        the frame's array is not put back.
        """
        frame = self.array
        self.frames = frame
        self.array = self.captures
        try:
            yield lambda: self.frames is not frame
        finally:
            if self.frames is frame:
                self.captures = self.array
                self.array = frame
            self.frames = None

    def cubeArray(self) -> ShadowMapCubeArray:
        """The cube-map array holding every point light's cube."""
        if self.cube_array is None:
            self.cube_array = ShadowMapCubeArray(
                self.owner.shadow_cube_resolution, self.owner.shader_program.MAX_SHADOW_LIGHTS)
        return self.cube_array

    def cube(self, slot: int) -> ShadowMapCube:
        """The cube map of ``slot``, where the driver has no cube-map arrays."""
        if self.cubes is None:
            self.cubes = {}
        if slot not in self.cubes:
            self.cubes[slot] = ShadowMapCube(self.owner.shadow_cube_resolution)
        return self.cubes[slot]
