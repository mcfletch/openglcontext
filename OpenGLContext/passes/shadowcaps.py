"""Detect OpenGL capabilities relevant to shadow mapping.

The shadow subsystem adapts to the driver: hardware PCF on depth textures is
always available on the core-profile 3.3 baseline, while soft-shadow and
single-pass techniques are enabled only when the matching extensions/version are
present. ``ShadowCapabilities`` queries this once and chooses a technique per
light type, degrading gracefully.

The technique-selection logic is a pure function of the detected feature set, so
it can be unit-tested via :meth:`ShadowCapabilities.from_features` without a GL
context.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.capabilities import RenderCapabilities, reset_detected as _reset_device

from OpenGLContext.passes.shadersource import CUBE_ARRAY_MAX_SHADOW_LIGHTS, HARD_MAX_SHADOW_LIGHTS
from OpenGLContext.render.device import DeviceUnavailable

log = logging.getLogger(__name__)


#: What each GL context turned out to be able to do, keyed by the context
#: itself. See :meth:`ShadowCapabilities.detect`.
_DETECTED: "dict[Any, ShadowCapabilities]" = {}


def _current_gl_context() -> Any:
    """The GL context these capabilities would be about, or None if there is
    none current.

    The answer describes the driver and the context, not the
    :class:`~OpenGLContext.context.Context` object that happens to be asking --
    and the caller with the most reason to ask, a shader compile, has no object
    to offer, only the knowledge that a context is current.
    """
    try:
        return render_backend.current().context_key()
    except DeviceUnavailable:
        return None


def reset_detected() -> None:
    """Forget every context's capabilities, so the next ask reaches the driver.

    A memo that lives as long as the process decides the answer for whatever
    runs after it; a test suite that switches GL contexts under one process
    calls this between tests.
    """
    _DETECTED.clear()
    _reset_device()


class ShadowCapabilities:
    """Feature set and chosen techniques for shadow rendering."""

    # Only capabilities the shadow subsystem actually consumes are detected. An
    # earlier version advertised has_geometry_layered / has_float_color (VSM) /
    # has_seamless_cube / has_aniso / max_array_layers / a pcf_kernel size and a
    # 'single' directional technique that no code path implements -- detecting a
    # tier the renderer can't use invites callers to branch on a phantom feature
    #. Those were dropped; the fields below each gate real code.
    def __init__(
        self,
        gl_version: tuple[int, int] = (3, 3),
        has_texture_gather: bool = False,
        has_cube_shadow: bool = True,
        has_cube_array: bool = False,
        has_depth_clamp: bool = False,
        max_texture_units: int = 16,
        total_vram_mb: int = 0,
        detected: bool = False,
        has_layered_clear: bool = False,
        has_vertex_layer: bool = False,
    ) -> None:
        self.gl_version = gl_version
        self.has_texture_gather = has_texture_gather   # glshadows: PCSS gather hint
        self.has_cube_shadow = has_cube_shadow         # shadowplan: point shadows at all
        self.has_cube_array = has_cube_array           # shaderpass: packed cube-array path
        self.has_depth_clamp = has_depth_clamp         # glshadows: depth-pass clamp
        self.max_texture_units = max_texture_units     # max_shadow_lights budget
        self.has_layered_clear = has_layered_clear     # shadowmap: every layer of the depth array cleared in one call
        self.has_vertex_layer = has_vertex_layer       # glshadows: the six faces of a cube drawn in one instanced draw
        self.total_vram_mb = total_vram_mb  # 0 = unknown (no NVX/ATI meminfo); cascade cap
        #: Whether this came from a real GL context rather than the fallback.
        #: Only a real answer is worth remembering; see :meth:`detect`.
        self.detected = detected

    # -- chosen techniques -------------------------------------------------
    @property
    def point_technique(self) -> str:
        """How to shadow point lights."""
        if self.has_cube_shadow:
            return 'cube'
        return 'none'

    def max_shadow_lights(self, reserved_units: int = 4) -> int:
        """How many shadow-casting lights the per-stage unit budget allows.

        With the packed layout the fragment-stage cost is
        ``shadowArray`` + ``shadowArrayRaw`` = 2 units always, plus point shadows:
        one ``samplerCubeArrayShadow`` (1 unit, independent of light count) when
        :attr:`has_cube_array`, else one ``samplerCubeShadow`` per shadow light.

        reserved_units -- fragment texture units kept for material maps.
        """
        HARD_MAX = CUBE_ARRAY_MAX_SHADOW_LIGHTS if self.has_cube_array else HARD_MAX_SHADOW_LIGHTS
        avail = self.max_texture_units - reserved_units
        if self.has_cube_array:
            capacity = HARD_MAX if avail >= 3 else 1
        else:
            capacity = avail - 2   # two array samplers + one cube sampler per light
        return max(1, min(HARD_MAX, capacity))

    # -- construction ------------------------------------------------------
    @classmethod
    def from_render_capabilities(cls, caps: 'RenderCapabilities') -> 'ShadowCapabilities':
        """The shadow subsystem's view of a device (pure, GL-free)."""
        return cls(
            gl_version=caps.version,
            has_texture_gather=caps.has('texture_gather'),
            has_cube_shadow=caps.version >= (3, 0),
            has_cube_array=caps.has('cube_map_array'),
            has_depth_clamp=caps.has('depth_clamp'),
            max_texture_units=int(caps.limit('max_texture_units', 16) or 16),
            has_layered_clear=caps.has('framebuffer_texture'),
            has_vertex_layer=caps.has('vertex_layer') and caps.has('framebuffer_texture'),
        )

    @classmethod
    def from_features(cls, extensions: set[str], gl_version: tuple[int, int],
                      max_texture_units: int = 16) -> 'ShadowCapabilities':
        """Build from an extension-name set and a desktop version (pure, GL-free)."""
        names = {n if n.startswith('GL_') else 'GL_' + n for n in extensions}
        return cls.from_render_capabilities(RenderCapabilities.from_strings(
            '%d.%d' % gl_version, names,
            limits={'max_texture_units': max_texture_units}))

    @classmethod
    def detect(cls, context: Optional[object] = None) -> 'ShadowCapabilities':
        """What the current GL context can do, asked once and remembered.

        Falls back to a conservative 3.3 baseline if querying fails (e.g. no
        current context) -- and that answer is *not* remembered, so a caller
        that asks before there is a context gets the real answer once there is.

        The question is worth memoising because reading it means pulling the
        driver's whole extension string and building a set from it, and a
        caller that asks per shader compile asks a great many times: it was
        measured at a tenth of a frame in a scene that streams new materials as
        it goes.

        What is remembered is keyed on the *GL* context, so a second window on
        a different driver tier gets its own answer even though ``context`` is
        the same object -- or, as from a shader compile, no object at all.
        """
        key = _current_gl_context()
        if key is not None:
            cached = _DETECTED.get(key)
            if cached is not None:
                return cached
        caps = cls._detect(context)
        if caps.detected and key is not None:
            _DETECTED[key] = caps
        return caps

    @classmethod
    def _detect(cls, context: Optional[object] = None) -> 'ShadowCapabilities':
        """The actual query; see :meth:`detect`."""
        device = RenderCapabilities.detect()
        caps = cls.from_render_capabilities(device)
        if not device.detected:
            return caps
        caps.total_vram_mb = int(device.limit('video_memory_kb', 0) or 0) // 1024
        caps.detected = True
        log.info(
            "Shadow capabilities: %s %s, gather=%s cube=%s cube_array=%s "
            "depth_clamp=%s units=%s",
            device.api, device.version, caps.has_texture_gather, caps.has_cube_shadow,
            caps.has_cube_array, caps.has_depth_clamp, caps.max_texture_units,
        )
        return caps
