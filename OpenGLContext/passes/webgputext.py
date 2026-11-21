"""Text on WebGPU: the atlas of drawn lines, and the quads that show them

The ``texture`` font draws a line of text with Pillow (:mod:`..scenegraph.text.pillowtext`)
into an atlas of lines (:mod:`..scenegraph.text.snippetatlas`) and shows it as
a quad over the line's ink.  :class:`TextPages` keeps the atlas on a WebGPU
device, one RGBA texture a page with white texels and the coverage as alpha, so
the shape's material colours and lights it like any other textured shape.
:func:`layout_quads` turns the placed lines into the quads' arrays, with no
device.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Optional

import numpy as np

from OpenGLContext.renderapi import rhi
from OpenGLContext.scenegraph import meshdata
from OpenGLContext.scenegraph.text import pillowtext
from OpenGLContext.scenegraph.text.snippetatlas import Placement, SnippetAtlas

__all__ = ['KEPT_LAYOUTS', 'PAGE_SIZE', 'TextPages', 'layout_quads']

#: The texels along a side of an atlas page.
PAGE_SIZE = 1024

#: How many laid-out texts are kept as vertex buffers.
KEPT_LAYOUTS = 512

#: A line placed for drawing: where it is on its page, its ink box in ems
#: (left, right, bottom, top), and the offset of its origin in the text.
Placed = tuple[Placement, tuple[float, float, float, float], float, float]


def layout_quads(placed: Sequence[Placed], size: float, page_size: int
                 ) -> dict[int, Optional[meshdata.ComposedArrays]]:
    """For each atlas page the lines are on, the quads over their ink

    ``size`` is the em in the text's units.  Each line is a quad of two
    triangles facing +z, its texture coordinates the line's texels on the page.
    """
    quads: dict[int, list[Placed]] = {}
    for each in placed:
        quads.setdefault(each[0].page, []).append(each)
    found: dict[int, Optional[meshdata.ComposedArrays]] = {}
    for page, lines in quads.items():
        positions: list[tuple[float, float, float]] = []
        texcoords: list[tuple[float, float]] = []
        corners: list[int] = []
        for where, (left, right, bottom, top), x, y in lines:
            u0, v0, u1, v1 = where.texcoords(page_size)
            first = len(positions)
            for cx, cy, u, v in ((left, bottom, u0, v0), (right, bottom, u1, v0),
                                 (right, top, u1, v1), (left, top, u0, v1)):
                positions.append((x + cx * size, y + cy * size, 0.0))
                texcoords.append((u, v))
            corners.extend(first + index for index in (0, 1, 2, 0, 2, 3))
        found[page] = meshdata.arrays(
            np.array(positions, np.float32), np.tile(np.array((0.0, 0.0, 1.0), np.float32),
                                                     (len(positions), 1)),
            texcoords=np.array(texcoords, np.float32), indices=np.array(corners, np.uint32))
    return found


class TextPages:
    """A device's atlas of drawn lines: where each is, and the page textures"""

    def __init__(self, device: rhi.Device, page_size: int = PAGE_SIZE) -> None:
        self.device = device
        self.page_size = page_size
        self.packing = SnippetAtlas(page_size)
        self.textures: list[rhi.Texture] = []
        self._frame: Optional[int] = None

    def begin(self, frame: Optional[int]) -> None:
        """Mark what is asked for from now on as used in ``frame``."""
        if frame is not None and frame != self._frame:
            self._frame = frame
            self.packing.tick()

    def snippet(self, face: pillowtext.Face, text: str, em: float
                ) -> Optional[tuple[Placement, tuple[float, float, float, float]]]:
        """Where ``text`` drawn from ``face`` at an ``em`` pixel em is, and its ink box in ems.

        None for text with no ink or a line wider than a page.  A line not yet
        in the atlas is drawn and written to its page.
        """
        key = (face, em, text)
        found = self.packing.find(key)
        if found is not None:
            return found, self.packing.payload(key)
        line = pillowtext.draw_line(face, text, size=1.0, pixels_per_unit=em)
        if line.image is None:
            return None
        width, height = line.image.size
        if width > self.page_size or height > self.page_size:
            return None
        box = (line.left, line.right, line.bottom, line.top)
        placed = self.packing.place(key, width, height, box)
        coverage = np.ascontiguousarray(np.asarray(line.image.getchannel('A'))[::-1])
        texels = np.full(coverage.shape + (4,), 255, np.uint8)
        texels[..., 3] = coverage
        self.texture(placed.page).write(texels, x=placed.x, y=placed.y)
        return placed, box

    def texture(self, page: int) -> rhi.Texture:
        """The texture of ``page``, made the first time it is asked for."""
        while len(self.textures) <= page:
            made = self.device.create_texture(
                self.page_size, self.page_size, 'rgba8unorm',
                rhi.TextureUsage.SAMPLED | rhi.TextureUsage.COPY_DST | rhi.TextureUsage.COPY_SRC)
            made.write(np.zeros((self.page_size, self.page_size, 4), np.uint8))
            self.textures.append(made)
        return self.textures[page]
