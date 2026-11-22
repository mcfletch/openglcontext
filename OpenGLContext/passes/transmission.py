"""KHR_materials_transmission support: backdrop capture + capability selection.

Transmission (glass) needs the opaque scene as a texture the transmissive shader
can sample at the refracted screen position. After the opaque geometry is drawn,
:class:`TransmissionBuffer` copies the view's rectangle of the colour buffer --
one view's tile where a window shows several -- into a mipmapped texture
(the mip chain gives roughness-blurred / frosted transmission), which the PBR
fragment shader reads on unit :data:`TransmissionBuffer.UNIT`.

The full path costs a full-screen copy + mipmap generation per frame, so on a
software rasteriser (or by request) we fall back to a cheap alpha-blend
approximation instead -- see :func:`resolve_mode`.
"""
from __future__ import annotations

import numpy as np
import math
from collections.abc import Iterable
from typing import Optional

from OpenGL.GL import (
    GL_READ_BUFFER, GL_READ_FRAMEBUFFER, GL_READ_FRAMEBUFFER_BINDING,
    GL_COLOR_ATTACHMENT0,
    glReadBuffer, glGetIntegerv,
)

from OpenGLContext import renderoptions
from OpenGLContext.render import resources
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject

# Transmission backdrop sampler unit, within the 16-unit budget;
# see the unit map in pbrpass.PBR_UNITS. Sits just above the material maps.
TRANSMISSION_UNIT = 12

_SOFTWARE = ('llvmpipe', 'softpipe', 'swrast', 'software')


def resolve_mode(renderer: str = '', requested: str = '') -> str:
    """Choose the transmission path: 'full', 'blend', or 'off'.

    ``requested`` is ``ContextDefinition.transmission``; 'auto' or empty falls
    back to ``OPENGLCONTEXT_TRANSMISSION`` and then to the renderer, which is
    full on real GPUs and blend on a software rasteriser.
    """
    env = (requested or '').strip().lower()
    if env in ('', 'auto'):
        env = renderoptions.env_text_once('OPENGLCONTEXT_TRANSMISSION').lower()
    if env in ('off', 'none', '0'):
        return 'off'
    if env in ('blend', 'fake'):
        return 'blend'
    if env in ('full', 'on', '1'):
        return 'full'
    r = (renderer or '').lower()
    if any(s in r for s in _SOFTWARE):
        return 'blend'
    return 'full'


class TransmissionBuffer(object):
    """A mipmapped colour texture holding the opaque backdrop for transmission."""

    UNIT = TRANSMISSION_UNIT

    def __init__(self) -> None:
        self.tex: Optional[TextureObject] = None
        self.w = 0
        self.h = 0
        self.levels = 1

    def ensure_size(self, w: int, h: int) -> bool:
        w, h = max(1, int(w)), max(1, int(h))
        if self.tex is not None and (w, h) == (self.w, self.h):
            return True
        if self.tex is not None:
            self.tex.delete()
            self.tex = None
        self.w, self.h = w, h
        self.levels = max(1, int(math.floor(math.log2(max(w, h)))) + 1)
        self.tex = resources.create_texture(TextureDescription(
            w, h, TextureFormat.RGB8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST,
            mip_levels=self.levels))
        self.tex.set_sampling(SamplerDescription(
            FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.LINEAR,
            WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
        self.tex.unbind()
        return True

    def capture(self, x: int = 0, y: int = 0) -> None:
        """Copy the read framebuffer's *colour* attachment into the texture + mips.

        The copy is the texture's size, with its lower-left corner at ``(x, y)``
        in the framebuffer: the rectangle of the view being drawn, since the
        shader addresses the backdrop by where a point falls in that view.

        Explicitly reads COLOR_ATTACHMENT0: under MRT the current read buffer may
        be the object-id attachment, and copying that would capture pick ids as the
        transmission backdrop. The caller's read buffer is saved and
        restored. The copy assumes a linear (non-sRGB) colour FBO, so the RGB8
        backdrop is sampled and refracted in the same space the shader shades in.
        """
        from OpenGLContext.capture import presented_buffer

        prev_buffer = int(glGetIntegerv(GL_READ_BUFFER))
        read_fbo = int(glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING))
        # COLOR_ATTACHMENT0 is only valid on a framebuffer object; the default
        # framebuffer holds the frame in the back buffer, or in the front one
        # where it has no back buffer -- an offscreen surface may have none, and
        # naming a buffer that is not there is GL_INVALID_OPERATION.  Only the
        # read binding is known to be the default framebuffer here, so that is
        # the one asked.
        glReadBuffer(
            GL_COLOR_ATTACHMENT0 if read_fbo != 0
            else presented_buffer(GL_READ_FRAMEBUFFER))
        if self.tex is None:
            return                      # nothing sized yet, so nothing to copy into
        self.tex.copy_from_framebuffer(int(x), int(y), self.w, self.h)
        self.tex.generate_mipmaps()
        self.tex.unbind()
        glReadBuffer(prev_buffer)

    def bind(self) -> None:
        if self.tex is None:
            return                      # nothing sized yet, so nothing to bind
        self.tex.bind(self.UNIT)
        resources.select_texture_unit(0)

    @property
    def max_lod(self) -> float:
        return float(self.levels - 1)

    def release(self) -> None:
        if self.tex is not None:
            try:
                self.tex.delete()
            except Exception:
                pass
            self.tex = None


class TransmissionBackdrops(object):
    """A pass's backdrops, one for each size of view it draws glass in.

    A backdrop is exactly the size of the view it was captured from, and the
    views of one window can differ in size, so each size keeps its own texture
    rather than one being reallocated for every view of every frame. Views of
    one size share a backdrop, each capturing into it before its own glass is
    drawn.
    """

    def __init__(self) -> None:
        self.buffers: dict[tuple[int, int], TransmissionBuffer] = {}

    def for_view(self, width: int, height: int,
                 sizes: Iterable[tuple[int, int]] = ()) -> TransmissionBuffer:
        """The backdrop for a view ``width`` by ``height``, allocated if it is new.

        ``sizes`` are the sizes of every view in the frame; a backdrop of any
        other size belongs to a layout that is gone, and is released.
        """
        key = (max(1, int(width)), max(1, int(height)))
        keep = {(max(1, int(w)), max(1, int(h))) for w, h in sizes} | {key}
        for stale in [size for size in self.buffers if size not in keep]:
            self.buffers.pop(stale).release()
        buffer = self.buffers.get(key)
        if buffer is None:
            buffer = self.buffers[key] = TransmissionBuffer()
            buffer.ensure_size(*key)
        return buffer

    def release(self) -> None:
        """Release every backdrop."""
        buffers, self.buffers = self.buffers, {}
        for buffer in buffers.values():
            buffer.release()
