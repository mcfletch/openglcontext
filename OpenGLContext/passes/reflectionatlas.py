"""The one texture every reflection of a frame is drawn into, and read from.

Each reflection is a tile of :class:`ReflectionAtlas`, placed by
:class:`~OpenGLContext.passes.reflectiontiles.TilePacker`. One target means one
framebuffer takes every viewport of a shared submission, and one texture bound
on :data:`~OpenGLContext.passes.reflection.REFLECTION_UNIT` serves every
reflective draw of the frame, so no reflective draw rebinds a texture. Its size
is a share of the window's pixels (``ContextDefinition.reflectionAtlas``,
:func:`atlas_size`), however many mirrors there are.

The colour is linear HDR (``RGBA16F``) with alpha 0 wherever a mirror view
drew nothing, which is where a mirror shows the environment probe. Three mip
levels are allocated for rough mirrors, which read a blurred level; the
four-texel gutter round each tile keeps those levels inside it, and is cleared
with the tile, so what they blur in at the edge is nothing rather than
whatever a tile there held before.

A mirror seen in another mirror shows the reflection it had the frame before.
:meth:`ReflectionAtlas.keep` copies the tiles those reflections are in aside
before a frame's mirror views are drawn, and they read the copy, since a draw
may not read the texture it is drawing into.

Each call leaves the GL state it found: the clear colour, the texture on the
active unit and both framebuffer bindings. The atlas's texture is worked on
through :data:`~OpenGLContext.passes.reflection.REFLECTION_UNIT`, the unit it
is read from. :meth:`ReflectionAtlas.begin` begins a pass on the atlas's target
that keeps what it holds, and :meth:`ReflectionAtlas.end` ends it.
"""
from __future__ import annotations

import contextlib
import math
from collections.abc import Iterable, Iterator
from typing import Optional

from OpenGLContext.passes.reflection import REFLECTION_UNIT, TileRect
from OpenGLContext.passes.reflectiontiles import GUTTER
from OpenGLContext.render import resources, targets
from OpenGLContext.render.device import (
    ColorOps, DepthOps, FilterMode, LoadOp, MipmapMode, SamplerDescription, TextureDescription,
    TextureFormat, TextureKind, TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.render.targets import RenderPass, RenderTarget

__all__ = ['LEVELS', 'FILL', 'atlas_size', 'ReflectionAtlas']

#: Mip levels the atlas holds: the full texels and two blurred ones.
LEVELS = 3

#: The share of the atlas a frame's tiles are budgeted to fill. Shelves of
#: power-of-two heights and a gutter round every tile leave the rest empty, so
#: a budget of the whole atlas would ask for tiles the packer cannot place.
FILL = 0.5

#: Atlas sides are a multiple of this many texels.
_STEP = 16


def atlas_size(width: int, height: int, share: float) -> tuple[int, int]:
    """An atlas of ``share`` of a ``width`` by ``height`` window's pixels.

    The window's own shape, each side scaled by the square root of the share
    and rounded up to a multiple of 16 texels.
    """
    side = math.sqrt(max(float(share), 0.0))

    def texels(extent: float) -> int:
        return max(_STEP, int(math.ceil(extent * side / _STEP)) * _STEP)

    return texels(width), texels(height)


class ReflectionAtlas:
    """Linear HDR colour and depth, with a tile per reflection.

    Allocated on first use and again whenever the size it is asked for
    changes, which clears every tile.
    """

    UNIT = REFLECTION_UNIT

    def __init__(self) -> None:
        self.size: tuple[int, int] = (0, 0)
        self.target: Optional[RenderTarget] = None
        self.texture: Optional[TextureObject] = None
        self.depth: Optional[TextureObject] = None
        #: Whether the blurred levels hold what level 0 holds.
        self.mipmapped = False
        #: The copy of the last frame's reflections, and its target.
        self.kept: Optional[TextureObject] = None
        self._kept_target: Optional[RenderTarget] = None
        self._pass: Optional[RenderPass] = None

    def ensure_size(self, width: int, height: int) -> bool:
        """Hold an atlas of ``width`` by ``height`` texels; True where it was made anew."""
        width, height = max(1, int(width)), max(1, int(height))
        if (width, height) == self.size and self.target is not None:
            return False
        self.release()
        # A driver refusing any step leaves nothing allocated behind it.
        try:
            with self._on_unit():
                self.texture = resources.create_texture(TextureDescription(
                    width, height, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER,
                    mip_levels=LEVELS))
                self.texture.set_sampling(SamplerDescription(
                    FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.LINEAR,
                    WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE, mip_levels=LEVELS))
                # A texture rather than a renderbuffer: OpenGL ES reads depth back only from a texture.
                self.depth = resources.create_texture(TextureDescription(
                    width, height, TextureFormat.DEPTH24, TextureUsage.RENDER | TextureUsage.SAMPLED))
            self.target = targets.create_target(
                [TextureTarget(self.texture)], TextureTarget(self.depth), 'reflection atlas')
            self.target.check()
        except BaseException:
            self.release()
            raise
        self.size = (width, height)
        return True

    def _slot(self, rect: TileRect) -> TileRect:
        """``rect`` grown by the gutter each side, within the atlas."""
        x, y, width, height = rect
        x0, y0 = max(0, x - GUTTER), max(0, y - GUTTER)
        x1 = min(self.size[0], x + width + GUTTER)
        y1 = min(self.size[1], y + height + GUTTER)
        return x0, y0, max(0, x1 - x0), max(0, y1 - y0)

    def keep(self, tiles: Iterable[TileRect]) -> None:
        """Copy ``tiles`` of the atlas aside, each with its gutter, for the
        mirror views about to be drawn to read."""
        width, height = self.size
        if not self.kept:
            with self._on_unit():
                self.kept = resources.create_texture(TextureDescription(
                    width, height, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
                self.kept.set_sampling(SamplerDescription(
                    FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE,
                    WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
            self._kept_target = targets.create_target([TextureTarget(self.kept)], None, 'reflection atlas copy')
        assert self.target is not None and self._kept_target is not None
        for slot in {self._slot(tile) for tile in tiles}:
            if slot[2] and slot[3]:
                self.target.blit(self._kept_target, slot, slot)

    def bind_kept(self) -> None:
        """Put the copy :meth:`keep` made on :data:`REFLECTION_UNIT`."""
        self._bind_unit(self.kept)

    def begin(self) -> RenderPass:
        """Draw into the atlas from here, keeping what it holds; the pass to end with :meth:`end`."""
        assert self.target is not None
        self.mipmapped = False
        self._pass = self.target.begin([ColorOps(load=LoadOp.LOAD)], DepthOps(load=LoadOp.LOAD))
        return self._pass

    def clear(self, rect: TileRect) -> None:
        """Clear one tile and its gutter to nothing: alpha 0, the far plane.

        The viewport is left on the tile, for its mirror view to draw in.
        """
        assert self._pass is not None
        self._pass.set_viewport(*rect)
        self._pass.set_scissor(*self._slot(rect))
        self._pass.clear(color=(0.0, 0.0, 0.0, 0.0), depth=1.0)
        self._pass.set_scissor(*rect)

    def end(self, drawing: RenderPass, mipmap: bool = False) -> None:
        """Stop drawing into the atlas, blurring its levels where ``mipmap``."""
        drawing.end()
        self._pass = None
        if mipmap:
            if self.texture is not None:
                with self._on_unit():
                    self.texture.generate_mipmaps()
            self.mipmapped = True

    def bind(self) -> None:
        """Put the atlas on :data:`REFLECTION_UNIT` for the mirrors to read."""
        self._bind_unit(self.texture)

    def unbind(self) -> None:
        """Leave nothing on :data:`REFLECTION_UNIT`, while the atlas is drawn into.

        A program that could sample the texture it draws into makes a feedback
        loop, which GL leaves undefined.
        """
        self._bind_unit(None)

    def _bind_unit(self, texture: Optional[TextureObject]) -> None:
        """Leave ``texture`` (None for nothing) on :data:`REFLECTION_UNIT`, and unit 0 active."""
        resources.bind_texture(TextureKind.TEXTURE_2D, 0 if texture is None else texture.id, self.UNIT)
        resources.select_texture_unit(0)

    @contextlib.contextmanager
    def _on_unit(self) -> Iterator[None]:
        """:data:`REFLECTION_UNIT` active, for a texture to be made or worked on there, and
        what that unit held and which unit was active put back after."""
        active = resources.active_texture_unit()
        resources.select_texture_unit(self.UNIT)
        held = resources.bound_texture(TextureKind.TEXTURE_2D)
        try:
            yield
        finally:
            resources.bind_texture(TextureKind.TEXTURE_2D, held)
            resources.select_texture_unit(active)

    def release(self) -> None:
        """Give back the atlas's GL names; the next use allocates again."""
        if self._pass is not None:
            self._pass.end()
            self._pass = None
        for target in (self.target, self._kept_target):
            if target is not None:
                target.delete()
        for owned in (self.texture, self.depth, self.kept):
            if owned is not None:
                owned.delete()
        self.target = self._kept_target = None
        self.texture = self.depth = self.kept = None
        self.size = (0, 0)
        self.mipmapped = False
