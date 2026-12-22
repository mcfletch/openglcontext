"""Cascade-count controller and shadow-map GL-resource pool for ShadowMapMixin.

Two self-contained responsibilities that back ``ShadowMapMixin``'s per-light
render orchestration:

* :class:`_CascadeControllerMixin` -- the fps-adaptive directional-cascade count
  state machine (VRAM cap + ramp-up/shed on measured frame rate, or an env pin).
* :class:`_ShadowMapPoolMixin` -- lazy allocation and teardown of the shared depth
  array, the point-light cube-array, and per-slot cube fallbacks.

Both are mixed into ``ShadowMapMixin`` (which itself mixes into ``FlatPass``), so
``self`` is the pass and the orchestration methods read this state directly.
"""
from __future__ import annotations

import os
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Optional

from OpenGLContext.passes import shadowcascades
from OpenGLContext.passes.shadowmap import ShadowMapArray, ShadowMapCube, ShadowMapCubeArray
from OpenGLContext.passes.shadowcaps import ShadowCapabilities
from OpenGLContext.passes.disposal import PassResources

log = logging.getLogger(__name__)


class _CascadeControllerMixin:
    """Fps-adaptive directional-cascade count (VRAM cap + frame-rate ramp)."""

    if TYPE_CHECKING:
        _shadow_caps: Optional[ShadowCapabilities]
        shadow_cascades: int
        shadow_cascades_adaptive: bool
        shader_program: Any

    # Adaptive-cascade controller state.
    _adaptive_cascades: int = 1     # current effective count (ramps up with headroom)
    _cascade_up_streak: int = 0
    _cascade_cooldown: int = 0      # frames to wait before probing upward again
    _CASCADE_FPS_UP: float = shadowcascades.FPS_UP
    _CASCADE_FPS_DOWN: float = shadowcascades.FPS_DOWN
    _CASCADE_UP_FRAMES: int = shadowcascades.UP_FRAMES
    _CASCADE_COOLDOWN: int = shadowcascades.COOLDOWN

    def _vramCascadeCap(self) -> int:
        """Max cascades the GPU's VRAM budget allows (cascades are a premium)."""
        caps = self._shadow_caps
        vram = getattr(caps, 'total_vram_mb', 0) if caps else 0
        budget = int(max(1, min(self.shadow_cascades,
                                self.shader_program.MAX_CASCADES)))
        if not vram:
            return min(budget, 2)      # unknown VRAM: stay conservative
        if vram < 3000:
            return 1                   # <3 GB: single cascade only
        if vram < 6000:
            return min(budget, 2)
        return budget                  # >=6 GB ("lots of VRAM"): full budget

    def _cascadeCeiling(self) -> int:
        """The most cascades :meth:`_effectiveCascades` can answer: the pinned count, else what the VRAM budget allows"""
        from OpenGLContext import renderoptions
        forced = int(renderoptions.number(
            self, 'shadowCascades',
            renderoptions.env_number('OPENGLCONTEXT_SHADOW_CASCADES', 0,
                                     integer=True)))
        most = self.shader_program.MAX_CASCADES
        return int(max(1, min(forced or self._vramCascadeCap(), most)))

    def _effectiveCascades(self) -> int:
        """Adaptive cascade count: ramp up only with VRAM and fps headroom.

        Cascades are enabled *if and only if* we have the VRAM for them and are
        rendering well above 60 fps; if the frame rate sags to 60 we shed a
        cascade immediately. This keeps shadows from dragging a scene below
        60 fps while still using the extra quality when the GPU can afford it.

        ``ContextDefinition.shadowCascades`` (or ``OPENGLCONTEXT_SHADOW_CASCADES``)
        pins the count to a fixed value and bypasses the fps probe entirely.  The
        shared depth array is allocated at its full ``MAX_CASCADES`` size and
        never reallocated, so the only source of frame-to-frame variation is how
        many of those layers get rendered; pinning it makes shadow output
        deterministic for reference-image regression and CI.
        """
        from OpenGLContext import renderoptions
        forced = int(renderoptions.number(
            self, 'shadowCascades',
            renderoptions.env_number('OPENGLCONTEXT_SHADOW_CASCADES', 0,
                                     integer=True)))
        if forced:
            return int(max(1, min(forced, self.shader_program.MAX_CASCADES)))
        cap = self._vramCascadeCap()
        if not self.shadow_cascades_adaptive:
            return int(max(1, min(self.shadow_cascades, cap,
                                  self.shader_program.MAX_CASCADES)))
        fc = getattr(getattr(self, 'context', None), 'frameCounter', None)
        fps = fc.recentFps() if fc is not None else 0.0
        cur = max(1, min(self._adaptive_cascades, cap))
        if self._cascade_cooldown > 0:
            self._cascade_cooldown -= 1
        if fps and fps < self._CASCADE_FPS_DOWN and cur > 1:
            cur -= 1                                   # shed a cascade at once
            self._cascade_up_streak = 0
            self._cascade_cooldown = self._CASCADE_COOLDOWN   # don't immediately re-probe
        elif (fps > self._CASCADE_FPS_UP and cur < cap
              and self._cascade_cooldown == 0):
            self._cascade_up_streak += 1
            if self._cascade_up_streak >= self._CASCADE_UP_FRAMES:
                cur += 1                               # earn one after sustained headroom
                self._cascade_up_streak = 0
        else:
            self._cascade_up_streak = 0
        self._adaptive_cascades = cur
        return cur


class _ShadowMapPoolMixin(PassResources):
    """Lazy alloc + teardown of the shared depth array / cube-array / cube maps."""

    if TYPE_CHECKING:
        shader_program: Any
        shadow_resolution: int
        shadow_cube_resolution: int

    _shadow_caps: Optional[ShadowCapabilities] = None
    # Spot maps and directional cascades share one depth array;
    # point lights share one cube-array when the driver supports it, else fall
    # back to one cube map per slot.
    _shared_array: Optional[ShadowMapArray] = None
    #: The depth array the captures' spot maps and cascades are drawn into (:meth:`captureShadowMaps`), while it is not in use.
    _capture_array: Optional[ShadowMapArray] = None
    #: The frame's depth array while the captures' is in use.
    _frame_array: Optional[ShadowMapArray] = None
    #: The layers the shared depth array is allocated with; 0 until the shadow pass says what its lights need.
    _shadow_layers: int = 0
    _shared_cube_array: Optional[ShadowMapCubeArray] = None
    _maps_cube: Optional[dict[int, ShadowMapCube]] = None
    #: The frame's per-light shadow bindings, built by the shadow pass and
    #: dropped with the maps they refer to.
    _shadow_bindings: Optional[list[dict]] = None
    _directional_held: Optional[dict[Any, Any]] = None

    def disposeResources(self) -> None:
        """Release the shadow maps; see :meth:`disposeShadowMaps`."""
        self.disposeShadowMaps()
        super().disposeResources()

    def disposeShadowMaps(self) -> None:
        """Release every shadow FBO + depth texture this pass allocated.

        The map pools (the shared depth array, the captures' depth array, the point cube-array, and any
        per-slot cube fallbacks) are created lazily and live for the pass's
        lifetime; nothing else frees them, so a context resize, a scenegraph
        swap that replaces the cached pass, or a context close would otherwise
        leak the GL objects (the pool classes have no finalizer -- deliberately,
        so GC never touches GL). :meth:`disposeResources` calls this, with the
        owning context current. Idempotent.
        """
        pools: list[Any] = []
        for pool in (self._shared_array, self._capture_array, self._frame_array, self._shared_cube_array):
            if pool is not None and all(pool is not other for other in pools):
                pools.append(pool)
        for pool in pools:
            try:
                pool.cleanup()
            except Exception as err:
                log.debug("shadow map cleanup failed: %s", err)
        for cube in (self._maps_cube or {}).values():
            try:
                cube.cleanup()
            except Exception as err:
                log.debug("cube shadow map cleanup failed: %s", err)
        self._shared_array = None
        self._capture_array = None
        self._frame_array = None
        self._shadow_layers = 0
        self._shared_cube_array = None
        self._maps_cube = None
        self._shadow_bindings = None
        # Drop the per-light depth-map reuse cache: its entries key on the
        # now-freed textures, so a fresh allocation must re-render rather than
        # reuse a stale hit.
        self._depth_map_cache = None
        self._directional_held = None
        # Drop the depth grouping cache: it holds render records for the
        # outgoing scene.
        self._depth_grouping_cache = None

    # -- map pools ---------------------------------------------------------
    def _array_layers(self) -> int:
        """Layer count of the shared spot+CSM depth array: the layers the casting lights use, else every slot's block"""
        s = self.shader_program
        full = int(s.MAX_SHADOW_LIGHTS * s.MAX_CASCADES)
        return min(self._shadow_layers, full) if self._shadow_layers else full

    def _reserveLayers(self, needed: int) -> None:
        """Have the shared depth array hold at least ``needed`` layers

        A driver works over every layer of an array sampled after a pass drew into it, so the array holds
        the layers the casting lights use. It grows when a light that needs more is added, which makes the
        maps again, and is not made smaller.
        """
        if needed > self._shadow_layers:
            self._shadow_layers = needed

    def _shared_map(self) -> ShadowMapArray:
        """The single depth array holding every spot map and CSM cascade.

        Spot slot ``s`` uses layer ``s*MAX_CASCADES``; directional slot ``s``
        cascade ``c`` uses layer ``s*MAX_CASCADES + c``.
        """
        if self._shared_array is None:
            self._shared_array = ShadowMapArray(self.shadow_resolution, self._array_layers())
        return self._shared_array

    @contextmanager
    def captureShadowMaps(self) -> Iterator[None]:
        """Draw and read spot maps and directional cascades in a depth array of the captures' own until the block ends

        A capture fits the cascades about the points it is drawn from and the frame fits them to its camera, so with an
        array for each, neither draws over what the other holds, and each map is drawn again only where what it shows
        changed. The frame's array and shadow bindings are back in force as the block ends. Point lights' cube maps do not
        depend on the camera and are the same for both.
        """
        held = self._shared_array, self._shadow_bindings
        self._frame_array = held[0]
        self._shared_array = self._capture_array
        try:
            yield
        finally:
            # Maps disposed of inside the block are not put back.
            if self._frame_array is held[0]:
                self._capture_array = self._shared_array
                self._shared_array, self._shadow_bindings = held
            self._frame_array = None

    def _cube_array_map(self) -> ShadowMapCubeArray:
        if self._shared_cube_array is None:
            self._shared_cube_array = ShadowMapCubeArray(
                self.shadow_cube_resolution, self.shader_program.MAX_SHADOW_LIGHTS)
        return self._shared_cube_array

    def _map_cube(self, slot: int) -> ShadowMapCube:
        if self._maps_cube is None:
            self._maps_cube = {}
        if slot not in self._maps_cube:
            self._maps_cube[slot] = ShadowMapCube(self.shadow_cube_resolution)
        return self._maps_cube[slot]

    def _ensureShadowCaps(self) -> ShadowCapabilities:
        if self._shadow_caps is None:
            self._shadow_caps = ShadowCapabilities.detect(getattr(self, 'context', None))
        return self._shadow_caps
