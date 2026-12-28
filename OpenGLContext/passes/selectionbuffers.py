"""Selection framebuffers for colour-based picking.

Two self-contained GL resource classes used by :class:`SelectionMixin`
(:mod:`OpenGLContext.passes.selection`):

* :class:`SelectionFBO` — a small FBO covering only the pick region, used by the
  legacy per-pick render path to keep selection fill cost low.
* :class:`SelectionBufferFBO` — a full-resolution Multiple-Render-Target buffer
  that writes object ids alongside scene colour during the forward pass, so a
  pick resolves to a 1x1 readback instead of a whole extra render.

Neither class references the pass; they hold render targets, so the
picking *logic* in :mod:`selection` stays free of framebuffer bookkeeping.
``bind`` begins a pass on the target and ``unbind`` ends it, which puts the
framebuffer and viewport that were current back.
:mod:`selection` re-exports both names, so
``from OpenGLContext.passes.selection import SelectionBufferFBO`` resolves.
"""
from __future__ import annotations

import numpy as np
from typing import Optional

from OpenGLContext.render import resources, targets
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import (
    ColorOps, DepthOps, FilterMode, LoadOp, MipmapMode, Renderbuffer, SamplerDescription,
    TextureFormat, TextureTarget,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.render.targets import RenderPass, RenderTarget
from OpenGLContext.passes.disposal import release_or_log
import logging
from OpenGLContext.render.backend import current_gl

log = logging.getLogger(__name__)

_NEAREST = SamplerDescription(FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE)

#: What the id attachment is cleared to: no object.
_NO_OBJECT = (0.0, 0.0, 0.0, 0.0)


def _target_texture(width: int, height: int, format: TextureFormat) -> TextureObject:
    """A texture of ``width`` by ``height`` with undefined contents, read without filtering."""
    texture = resources.new_texture()
    texture.specify(width, height, format)
    texture.set_sampling(_NEAREST)
    return texture


class _Holder:
    """What the two selection buffers share: a target over textures, a depth attachment, and the pass open on it."""

    def __init__(self) -> None:
        self.target: Optional[RenderTarget] = None
        self.color_texture: Optional[TextureObject] = None
        self.depth_renderbuffer: Optional[Renderbuffer] = None
        #: The depth attachment where the device cannot read depth back (ES): a
        #: texture, which the target reads through the backend's depth probe.
        #: ``None`` where a renderbuffer is read directly.
        self.depth_texture: Optional[TextureObject] = None
        self._pass: Optional[RenderPass] = None
        self._initialized = False
        #: The last size the driver would not make, which is not asked for again until :meth:`release`.
        self._refused: Optional[tuple[int, int]] = None

    @property
    def fbo(self) -> Optional[int]:
        """The framebuffer's name for code that calls the API itself, or None while there is no target."""
        return None if self.target is None else self.target.framebuffer

    @property
    def readyFramebuffer(self) -> Optional[int]:
        """The framebuffer to bind, or None while there is not one ready.

        ``_initialized`` and holding a framebuffer name are the same fact.  A
        caller about to bind needs the name, and asking for it this way is the
        form that cannot reach a bind with None.
        """
        return self.fbo if self._initialized else None

    def _depth_attachment(self, width: int, height: int) -> TextureTarget:
        """Make the depth storage: a renderbuffer where the device reads depth, a texture where only that is read."""
        if RenderCapabilities.detect().has('read_depth'):
            self.depth_renderbuffer = targets.create_renderbuffer(width, height, TextureFormat.DEPTH24)
            return TextureTarget(self.depth_renderbuffer)
        # ES cannot read a depth renderbuffer; a texture can be sampled.
        self.depth_texture = _target_texture(width, height, TextureFormat.DEPTH24)
        return TextureTarget(self.depth_texture)

    def _begin(self, colors: list[ColorOps], viewport: Optional[tuple[int, int, int, int]] = None) -> bool:
        """Begin a pass on the target, ending the one still open; False where there is none."""
        if not self._initialized or self.target is None:
            return False
        self._end()
        self._pass = self.target.begin(colors, DepthOps(load=LoadOp.LOAD), viewport=viewport)
        return True

    def _end(self) -> None:
        ended, self._pass = self._pass, None
        if ended is not None:
            ended.end()

    def unbind(self) -> None:
        """End the pass, which puts the framebuffer and viewport it found back."""
        self._end()

    def release(self) -> None:
        """Give back the GL names; the next use allocates them again."""
        self._cleanup()
        self._refused = None

    def _cleanup(self) -> None:
        """Clean up OpenGL resources."""
        self._end()
        target, self.target = self.target, None
        owned = [self.color_texture, self.depth_renderbuffer, self.depth_texture, *self._extra()]
        if target is not None:
            release_or_log('a selection target', target.delete)
        for item in owned:
            if item is not None:
                release_or_log('a selection attachment', item.delete)
        self.color_texture = self.depth_renderbuffer = self.depth_texture = None
        self._forget()
        self._initialized = False

    def _extra(self) -> list[Optional[TextureObject]]:
        return []

    def _forget(self) -> None:
        """Drop what the subclass keeps of the storage it released."""


class SelectionFBO(_Holder):
    """Framebuffer Object for optimized selection rendering.

    Renders selection pass to a small FBO covering only the pick region,
    dramatically reducing pixel fill cost for selection operations.
    """

    def __init__(self, max_width: int = 512, max_height: int = 512) -> None:
        """Initialize the selection FBO.

        Args:
            max_width: Maximum width of the FBO texture
            max_height: Maximum height of the FBO texture
        """
        super().__init__()
        self.max_width = max_width
        self.max_height = max_height
        self.current_width = 0
        self.current_height = 0

    def _forget(self) -> None:
        self.current_width = 0
        self.current_height = 0

    def _ensure_initialized(self, width: int, height: int) -> bool:
        """Ensure FBO is created and sized appropriately.

        Returns True if FBO is ready, False if FBO creation failed.
        """
        # Clamp to max size
        width = min(width, self.max_width)
        height = min(height, self.max_height)

        if width <= 0 or height <= 0:
            return False

        # Check if we need to create or resize
        if self._initialized and width <= self.current_width and height <= self.current_height:
            return True

        if self._refused == (width, height):
            return False

        # Clean up existing resources
        self._cleanup()

        try:
            self.color_texture = _target_texture(width, height, TextureFormat.RGBA8_UNORM)
            self.target = targets.create_target(
                [TextureTarget(self.color_texture)], self._depth_attachment(width, height), 'selection')
            self.target.check()
        except (current_gl().api_error, RuntimeError) as e:
            log.warning("Failed to create selection FBO: %s", e)
            self._cleanup()
            self._refused = (width, height)
            return False
        self.current_width = width
        self.current_height = height
        self._initialized = True
        return True

    def bind(self, region_x: int, region_y: int, region_width: int, region_height: int) -> bool:
        """Begin a pass on the FBO, cleared, with the viewport on the pick region.

        Args:
            region_x: Left edge of pick region in viewport coords
            region_y: Bottom edge of pick region in viewport coords
            region_width: Width of pick region
            region_height: Height of pick region

        Returns:
            True if FBO is bound and ready, False otherwise
        """
        if not self._ensure_initialized(region_width, region_height):
            return False
        if self.target is None:
            return False
        self._end()
        self._pass = self.target.begin(
            [ColorOps(clear=_NO_OBJECT)], DepthOps(), viewport=(0, 0, region_width, region_height))
        return True

    def read_pixel(self, local_x: int, local_y: int) -> int:
        """Read a pixel from the FBO.

        Args:
            local_x: X coordinate within the FBO (not viewport coords)
            local_y: Y coordinate within the FBO (not viewport coords)

        Returns:
            32-bit RGBA value as integer
        """
        assert self.target is not None
        pixel = np.ascontiguousarray(self.target.read_color(local_x, local_y, 1, 1))
        return int(pixel.view('<u4')[0, 0, 0])

    def read_depth(self, local_x: int, local_y: int) -> float:
        """The depth, in 0 to 1, of a pixel of the FBO.

        Read directly where the device can, and through a depth probe of the
        depth texture where it cannot.
        """
        assert self.target is not None
        return float(self.target.read_depth(local_x, local_y)[0, 0])


class SelectionBufferFBO(_Holder):
    """Full-resolution selection buffer using Multiple Render Targets (MRT).

    Renders object IDs alongside normal scene color during the forward pass,
    enabling zero-cost pick event processing via CPU-side buffer lookup.

    The buffer contains:
    - Color attachment 0: Normal scene color (blitted to screen)
    - Color attachment 1: Object ID encoded as RGBA8

    After each frame, the ID buffer is read back to CPU memory, and pick
    events are resolved by simple array lookup with no GPU interaction.
    """

    def __init__(self) -> None:
        """Initialize the selection buffer (lazy GPU resource creation)."""
        super().__init__()
        self.id_texture: Optional[TextureObject] = None          # Object ID buffer (attachment 1)
        self.width = 0
        self.height = 0

        # Object ID to path mapping (rebuilt each frame)
        self.id_map: dict = {}

    def _extra(self) -> list[Optional[TextureObject]]:
        return [self.id_texture]

    def _forget(self) -> None:
        self.id_texture = None
        self.width = 0
        self.height = 0

    def ensure_size(self, width: int, height: int) -> bool:
        """Ensure FBO is created and sized to match viewport.

        Args:
            width: Viewport width
            height: Viewport height

        Returns:
            True if FBO is ready, False on failure
        """
        width = int(width)
        height = int(height)

        if width <= 0 or height <= 0:
            return False

        # Check if already correct size
        if self._initialized and width == self.width and height == self.height:
            return True

        if self._refused == (width, height):
            return False

        # Need to recreate at new size
        self._cleanup()

        try:
            # Colour attachment 0 is the normal scene colour, attachment 1 the object ids as RGBA8.
            self.color_texture = _target_texture(width, height, TextureFormat.RGBA8_UNORM)
            self.id_texture = _target_texture(width, height, TextureFormat.RGBA8_UNORM)
            self.target = targets.create_target(
                [TextureTarget(self.color_texture), TextureTarget(self.id_texture)],
                self._depth_attachment(width, height), 'selection buffer')
            self.target.check()
        except (current_gl().api_error, RuntimeError) as e:
            log.warning("Failed to create selection buffer FBO: %s", e)
            self._cleanup()
            self._refused = (width, height)
            return False
        self.width = width
        self.height = height
        self._initialized = True
        # No full-framebuffer CPU mirror: picking reads 1x1 pixels on demand
        # from the FBO (read_pixel). A per-frame full-buffer readback both
        # stalls the GPU and, when allocated as array([0]*N), built a
        # multi-million-element Python list that froze the loop on large windows.
        log.debug("Selection buffer FBO created: %dx%d", width, height)
        return True

    def bind(self) -> bool:
        """Begin a pass on the buffer, keeping what it holds and writing both attachments.

        Returns:
            True if bound successfully
        """
        return self._begin([ColorOps(load=LoadOp.LOAD)])

    def clear(self) -> None:
        """Clear the id attachment and the depth buffer, in the pass :meth:`bind` began.

        Colour attachment 0 is cleared to the scene background by the caller and
        attachment 1 to zero (no object ID).
        """
        if self._pass is not None:
            self._pass.clear(color=_NO_OBJECT, depth=1.0, attachment=1)

    def read_pixel(self, x: int, y: int) -> tuple[int, float]:
        """Read (object_id, depth) at one pixel straight from the FBO.

        This replaces reading back the *entire* id+depth buffer every frame (a
        full-framebuffer glReadPixels that stalls the GPU and scales with window
        size). Picking only needs the pixels under the pick points, so we read
        1x1 on demand from the still-populated FBO (called at frame top, before
        this frame overwrites it).
        """
        if not self._initialized or self.target is None:
            return 0, 1.0
        x, y = int(x), int(y)
        if x < 0 or x >= self.width or y < 0 or y >= self.height:
            return 0, 1.0
        ids = np.ascontiguousarray(self.target.read_color(x, y, 1, 1, attachment=1))
        depth = float(self.target.read_depth(x, y)[0, 0])
        return int(ids.view('<u4')[0, 0, 0]), depth

    def blit_to_screen(self, target_width: int, target_height: int) -> None:
        """Blit the color buffer to the default framebuffer, which ends the pass.

        Args:
            target_width: Screen width
            target_height: Screen height
        """
        if not self._initialized or self.target is None:
            return
        self._end()
        self.target.blit(targets.window_target(), (0, 0, self.width, self.height),
                         (0, 0, target_width, target_height))

    def set_id_map(self, id_map: dict) -> None:
        """Set the object ID to path mapping for this frame."""
        self.id_map = id_map
