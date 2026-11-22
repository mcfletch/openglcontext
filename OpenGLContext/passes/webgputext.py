"""Text on WebGPU: the atlas of drawn lines, the quads that show them, the solid font's triangles and the bitmap font's glyphs

The ``texture`` font draws a line of text with Pillow (:mod:`..scenegraph.text.pillowtext`)
into an atlas of lines (:mod:`..scenegraph.text.snippetatlas`) and shows it as
a quad over the line's ink.  :class:`TextPages` keeps the atlas on a WebGPU
device, one RGBA texture a page with white texels and the coverage as alpha, so
the shape's material colours and lights it like any other textured shape.
:func:`layout_quads` turns the placed lines into the quads' arrays, with no
device.

The ``solid`` font is the triangles of its glyphs (:meth:`~OpenGLContext.scenegraph.text.toolsfont.ToolsSolidFont.placed_vertices`),
which :func:`solid_arrays` makes the arrays of a lit mesh from.  The ``bitmap`` font is white glyph quads at the pixel the text's origin
projects to, with no depth test; :class:`BitmapText` makes them as the GL renderer does and records them as a draw of the frame, over the
shader font's atlas as a device texture (:class:`~OpenGLContext.passes.webgpuoverlay.WebGPUFont`) with the overlay's program.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.passes import webgpunodes
from OpenGLContext.passes.shadersource import wgsl_source
from OpenGLContext.render.device import PrimitiveTopology
from OpenGLContext.render.state import BLEND_ALPHA, PipelineState
from OpenGLContext.renderapi import rhi
from OpenGLContext.scenegraph import meshdata
from OpenGLContext.scenegraph.text import pillowtext
from OpenGLContext.scenegraph.text.snippetatlas import Placement, SnippetAtlas

__all__ = ['KEPT_LAYOUTS', 'PAGE_SIZE', 'BitmapText', 'TextPages', 'anchor_of', 'bitmap_vertices', 'layout_quads', 'solid_arrays']

#: The texels along a side of an atlas page.
PAGE_SIZE = 1024

#: The bitmap font's bindings: the viewport of the part (a block of a ring, so a dynamic offset), the atlas and its sampler.
_GLYPH_GROUP = (
    rhi.BindingLayout(0, 'uniform', 'vertex', dynamic=True),
    rhi.BindingLayout(1, 'texture', 'fragment'),
    rhi.BindingLayout(2, 'sampler', 'fragment'),
)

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


def solid_arrays(rows: np.ndarray) -> Optional[meshdata.ComposedArrays]:
    """The arrays of a mesh of the solid font's triangles: ``rows`` are a normal and a position each, ``(n, 6)``; None where there are none."""
    if not len(rows):
        return None
    rows = np.ascontiguousarray(rows, np.float32)
    return meshdata.arrays(np.ascontiguousarray(rows[:, 3:6]), np.ascontiguousarray(rows[:, 0:3]), indices=np.arange(len(rows), dtype=np.uint32))


def anchor_of(model_view: np.ndarray, projection: np.ndarray, width: float, height: float) -> Optional[tuple[float, float]]:
    """Where the origin of a node placed by ``model_view`` falls in a viewport ``width`` by ``height``, in pixels from its lower left.

    None where the origin is behind the eye (:meth:`~OpenGLContext.scenegraph.text.shaderfont.ShaderBitmapFont.anchor`'s rule).
    """
    clip = np.array((0.0, 0.0, 0.0, 1.0)) @ np.asarray(model_view, 'd') @ np.asarray(projection, 'd')
    if clip[3] <= 1e-9:
        return None
    return ((clip[0] / clip[3] + 1.0) * 0.5 * float(width), (clip[1] / clip[3] + 1.0) * 0.5 * float(height))


def bitmap_vertices(font: Any, text: str, x: float, y: float) -> np.ndarray:
    """The glyph quads of ``text`` from its first line's lower left at ``(x, y)`` pixels, as the overlay's vertices (two triangles a character).

    ``font`` is a :class:`~OpenGLContext.passes.webgpuoverlay.WebGPUFont`.  A character outside the atlas is drawn as ``?``, a newline starts
    the next line 1.2 cells lower, and a vertex is ``x, y, u, v`` and white with a glyph's coverage as its alpha (the mask).
    """
    from OpenGLContext.ui.draw import STRIDE  # noqa: PLC0415 the overlay's vertex, kept with its use

    rows: list[tuple[float, ...]] = []
    cursor_x, cursor_y = x, y
    width, height = float(font.char_width), float(font.char_height)
    for char in text:
        if char == '\n':
            cursor_x, cursor_y = x, cursor_y - height * 1.2
            continue
        u0, v0, u1, v1 = font.glyph_uv(char)
        left, right, bottom, top = cursor_x, cursor_x + width, cursor_y, cursor_y + height
        for px, py, u, v in ((left, bottom, u0, v0), (right, bottom, u1, v0), (right, top, u1, v1),
                             (left, bottom, u0, v0), (right, top, u1, v1), (left, top, u0, v1)):
            rows.append((px, py, u, v, 1.0, 1.0, 1.0, 1.0, 1.0))
        cursor_x += width
    return np.array(rows, np.float32).reshape(-1, STRIDE)


class BitmapText:
    """The bitmap font's text as draws of a frame: one font atlas for each cell size, the overlay's program and a vertex buffer the frame's texts share.

    :meth:`draw` stages a text's quads and answers the :class:`~OpenGLContext.passes.webgpunodes.NodeDraw` that records them, depth test off and
    alpha blended, in the part's viewport.
    """

    def __init__(self, device: rhi.Device) -> None:
        self.device = device
        self.fonts: dict[int, Any] = {}
        self.ring = webgpunodes.UniformRing(device, 16)
        self._sampler = device.create_sampler(filter='linear', wrap='clamp', mip_levels=1)
        self._pipelines: dict[tuple, rhi.Pipeline] = {}
        self._groups: dict[tuple, rhi.BindGroup] = {}
        self._buffer: Optional[rhi.Buffer] = None
        self._capacity = 0
        self._used = 0
        self._serial = -1

    def font(self, height: int) -> Optional[Any]:
        """The atlas font (a :class:`~OpenGLContext.passes.webgpuoverlay.WebGPUFont`) for cells ``height`` pixels tall, None where the atlas is not available."""
        from OpenGLContext.passes.webgpuoverlay import WebGPUFont  # noqa: PLC0415 the overlay's font, kept with its use

        found = self.fonts.get(height)
        if found is None:
            made = WebGPUFont(self.device, height)
            if not made.initialize():
                return None
            found = self.fonts[height] = made
        return found

    def stage(self, serial: int, data: np.ndarray) -> tuple[rhi.Buffer, int]:
        """Write ``data`` (``(n, 9)`` floats) into the frame's vertex buffer: the buffer and the vertex it starts at.

        A buffer that is too small is replaced by a larger one, and the draws already staged keep the one they were written to.
        """
        if serial != self._serial:
            self._serial, self._used = serial, 0
        stride = data.shape[1] * 4
        if self._buffer is None or self._used + len(data) > self._capacity:
            self._capacity = max(2 * self._capacity, self._used + len(data), 512)
            self._buffer = self.device.create_buffer(rhi.BufferUsage.VERTEX, size=self._capacity * stride)
            self._used = 0
        first = self._used
        self._buffer.write(np.ascontiguousarray(data, np.float32), first * stride)
        self._used += len(data)
        return self._buffer, first

    def pipeline(self, target: webgpunodes.NodeTarget) -> rhi.Pipeline:
        key = (target.color_format, target.depth_format)
        found = self._pipelines.get(key)
        if found is None:
            from OpenGLContext.passes import webgpuoverlay  # noqa: PLC0415 the overlay's program, kept with its use

            state = PipelineState(topology=PrimitiveTopology.TRIANGLE_LIST, blend=BLEND_ALPHA)
            found = self._pipelines[key] = self.device.create_pipeline(pipelines.description(
                state, shader=wgsl_source('overlay.wgsl'), vertex_entry='overlay_vertex', fragment_entry='overlay_fragment',
                vertex_layouts=(webgpuoverlay.VERTEX_LAYOUT,), bind_groups=(_GLYPH_GROUP,), color_format=target.color_format,
                depth_format=target.depth_format))
        return found

    def group(self, pipeline: rhi.Pipeline, picture: rhi.Texture) -> rhi.BindGroup:
        key = (pipeline, self.ring.buffer, picture)
        found = self._groups.get(key)
        if found is None:
            if len(self._groups) > 32:
                self._groups.clear()
            found = self._groups[key] = self.device.create_bind_group(pipeline, 0, [
                rhi.BufferBinding(0, self.ring.buffer, size=16), rhi.TextureBinding(1, picture), rhi.SamplerBinding(2, self._sampler)])
        return found

    def draw(self, serial: int, font: Any, text: str, anchor: tuple[float, float], viewport: tuple[int, int],
             depth: float) -> Optional[webgpunodes.NodeDraw]:
        """The draw of ``text`` with its first line's lower left at ``anchor`` pixels of a ``viewport``; None where there are no glyphs."""
        atlas = self.font(int(font.cell[1]))
        if atlas is None or not text:
            return None
        data = bitmap_vertices(atlas, text, anchor[0], anchor[1])
        if not len(data):
            return None
        buffer, first = self.stage(serial, data)
        self.ring.begin(serial)
        block, offset = self.ring.add(np.array([viewport[0], viewport[1], 0, 0], np.float32).tobytes())
        count = len(data)
        picture = atlas.texture

        def record(encoder: rhi.RenderPassEncoder, target: webgpunodes.NodeTarget) -> None:
            pipeline = self.pipeline(target)
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, self.group(pipeline, picture), offsets=(offset,))
            encoder.set_vertex_buffer(0, buffer)
            encoder.draw(count, 1, 0, first_vertex=first)

        return webgpunodes.NodeDraw(record, depth, blended=True)
