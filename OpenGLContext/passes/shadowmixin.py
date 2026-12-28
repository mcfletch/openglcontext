"""Shadow maps for the shader-based pass.

:class:`ShadowMapMixin` gives :class:`~OpenGLContext.passes.flatcore.FlatPass` its
shadows: the settings, and ``shadows``, the :class:`~OpenGLContext.passes.glshadows.Shadows`
that draws each casting light's view of the scene into a depth map (a 2D map for spot
lights, a cascaded array for directional lights, a cube map for point lights) and sets
the maps on the lit programs. See docs/shadows.rst.
"""
from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Any, Optional

import numpy as np

from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext import renderoptions
from OpenGLContext.passes.disposal import PassResources
from OpenGLContext.passes.glshadows import SHADOW_NORMAL_OFFSET, Shadows
from OpenGLContext.passes.shadowplan import SPOT_PERSPECTIVE_LIMIT, spot_shadow_kind
from OpenGLContext.passes.shadowmath import (
    SHADOW_DEPTH_BIAS, SHADOW_MAX_RESOLUTION, SHADOW_POLYGON_OFFSET_FACTOR, SHADOW_POLYGON_OFFSET_UNITS,
    SHADOW_MIN_RESOLUTION,
    casts_shadow, light_depth_bias, per_light_shadow_resolution, shadow_intensity,
)

if TYPE_CHECKING:
    from OpenGLContext.passes.glshadows import _JointClaims

__all__ = (
    'ShadowMapMixin', 'shadow_read_order', 'spot_shadow_kind', 'casts_shadow', 'light_depth_bias',
    'per_light_shadow_resolution',
    'shadow_intensity', 'SHADOW_DEPTH_BIAS', 'SHADOW_MAX_RESOLUTION', 'SHADOW_MIN_RESOLUTION', 'SHADOW_NORMAL_OFFSET',
    'SHADOW_POLYGON_OFFSET_FACTOR', 'SHADOW_POLYGON_OFFSET_UNITS', 'SPOT_PERSPECTIVE_LIMIT',
)


def shadow_read_order(choice: str, vendor: str) -> str:
    """``lazy`` or ``eager``: the order the lit programs read shadow maps in, for the context's ``shadowing.mapReads``
    ``choice`` on a driver whose ``GL_VENDOR`` and ``GL_RENDERER`` are in ``vendor``

    ``auto`` is ``eager`` on NVIDIA and Intel drivers and ``lazy`` elsewhere. Reading every slot before the light walk
    is shorter than reading a light's map in the walk on a GTX 1650 Max-Q (fields camera of the town: 20.8 ms against
    23.7 ms of GPU time; the lane camera is unchanged) and on an Intel RPL-P under Mesa (fields 30 ms against 80, lane
    55 against 82); on a Radeon 8060S the two are equal.
    """
    if choice in ('lazy', 'eager'):
        return choice
    return 'eager' if any(name in vendor.lower() for name in ('nvidia', 'intel')) else 'lazy'


class ShadowMapMixin(PassResources):
    """A frame's shadow maps, drawn before its views and read by the lit programs."""

    if TYPE_CHECKING:
        def getModelView(self) -> np.ndarray: ...

    use_shadows: bool = False
    shadow_pass: bool = False
    shadow_resolution: int = 2048
    shadow_cube_resolution: int = 1024
    # Directional-shadow cascade budget. Each extra cascade re-renders + clears a
    # full-resolution depth layer every frame, so cascades are treated as a
    # *premium* feature: the effective count is scaled down from this ceiling by
    # available VRAM and measured frame rate. Set
    # shadow_cascades_adaptive=False to pin the count at shadow_cascades.
    shadow_cascades: int = 4
    shadow_cascades_adaptive: bool = True
    shadow_soft: bool = False

    #: The point a cube capture is drawn around and the distance its probes spread over, while a capture's shadows are
    #: drawn (:meth:`~OpenGLContext.passes.glzones.Zones.shadowsAround`); None for a frame's own, whose cascades are
    #: fitted to the view.
    _shadow_fit: Optional[tuple[np.ndarray, float]] = None
    _shadows: Optional[Shadows] = None

    @property
    def shadows(self) -> Shadows:
        """The pass's shadow maps, made on first use."""
        found = self._shadows
        if found is None:
            found = self._shadows = Shadows(self)
        return found

    @property
    def shadowBindings(self) -> Sequence[dict]:
        """What each shadow map of the frame binds to the programs, by slot; none before a shadow pass."""
        made = self._shadows
        return () if made is None else made.bindings or ()

    def disposeResources(self) -> None:
        """Release the shadow maps; see :meth:`disposeShadowMaps`."""
        self.disposeShadowMaps()
        super().disposeResources()

    def disposeShadowMaps(self) -> None:
        """Release every shadow framebuffer and depth texture this pass allocated (:meth:`Shadows.release
        <OpenGLContext.passes.glshadows.Shadows.release>`).
        """
        if self._shadows is not None:
            self._shadows.release()

    def prepareShadowReads(self, shader: Any) -> None:
        """Have the lit programs read shadow maps in the order the context's ``shadowing.mapReads`` names, and hold the
        code of soft shadows while the context asks for them

        Both change how the programs are compiled. Called before the frame's programs are compiled.
        """
        soft = getattr(shader, 'set_soft_shadows', None)
        if soft is not None:
            soft(self.shadow_soft)
        ask = getattr(shader, 'set_shadow_reads', None)
        if ask is None:
            return
        choice = renderoptions.option_choice(self, 'shadowing.mapReads')
        device = RenderCapabilities.detect() if choice == 'auto' else None
        ask(shadow_read_order(choice, '%s %s' % (device.vendor, device.renderer) if device is not None else ''))

    def instanceMinimum(self) -> int:
        """Smallest caster group worth one instanced depth draw.

        The host FlatPass overrides this with the environment-settled figure;
        the figure here serves the depth grouping without a whole pass.
        """
        return 8

    def renderShadowMaps(self, toRender: list) -> None:
        """Render depth maps for all shadow-casting lights this frame (:meth:`Shadows.render
        <OpenGLContext.passes.glshadows.Shadows.render>`).
        """
        self.shadows.render(toRender)

    def bindShadowUniforms(self, fitted: bool = True) -> None:
        """Bind rendered shadow maps onto every shadow-receiving program (:meth:`Shadows.bind
        <OpenGLContext.passes.glshadows.Shadows.bind>`).
        """
        self.shadows.bind(fitted)

    def bindNoShadows(self) -> None:
        """Have every shadow-receiving program read no shadow map (:meth:`Shadows.bindNoShadows
        <OpenGLContext.passes.glshadows.Shadows.bindNoShadows>`).
        """
        self.shadows.bindNoShadows()

    def captureShadowMaps(self) -> AbstractContextManager[None]:
        """Draw and read directional and spot maps in the captures' own depth array (:meth:`Shadows.captureShadowMaps
        <OpenGLContext.passes.glshadows.Shadows.captureShadowMaps>`).
        """
        return self.shadows.captureShadowMaps()

    def jointClaims(self) -> "_JointClaims":
        """The palette ranges the frame's figures hold, claimed once for the colour pass and every shadow view"""
        return self.shadows.jointClaims()

    def _beginDepthFrame(self) -> None:
        """Forget where the frame's figures read their joints: the next frame poses them again."""
        self.shadows._beginDepthFrame()
