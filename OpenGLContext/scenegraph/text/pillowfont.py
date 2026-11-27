"""The ``texture`` font: Text drawn by Pillow from an atlas of drawn lines

Each line of a Text node is drawn by Pillow (:mod:`pillowtext`) at a pixel em
chosen from the text's size on screen, and kept in an atlas of such lines
(:mod:`snippetatlas`), one per GL context. A Text node draws a quad over each
line's ink, one draw for each atlas page its lines are on. A page is one byte
a texel, read as white with that byte as alpha, and is bound as the base
colour map: the shape's material colours and lights the text, and the shape
is blended with the transparent shapes. Text casts no shadow.
"""
from __future__ import annotations

import functools
from collections import OrderedDict
from collections.abc import Iterable
from typing import Any, Optional

import numpy as np

from OpenGLContext import contextresources
from OpenGLContext.passes.drawingsize import output_viewport
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import resources
from OpenGLContext.render import state as render_state
from OpenGLContext.render.compat import MatrixStack, Primitive, TextureCombine, TextureFunction, TextureSource
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, Swizzle, TextureFormat, TextureKind, WrapMode,
)
from OpenGLContext.scenegraph.text import font, fontprovider, pillowtext
from OpenGLContext.scenegraph.text.snippetatlas import Placement, SnippetAtlas

__all__ = ['PillowTextFont', 'PillowTextProvider', 'TextAtlas']


#: The texels along a side of an atlas page.
PAGE_SIZE = 2048

#: How many drawn layouts each context keeps vertex buffers for.
KEPT_LAYOUTS = 512

#: How a page is sampled: smooth, with no mip chain, clamped at its edges.
PAGE_SAMPLING = SamplerDescription(
    FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE)

#: The fixed-function texture environment drawing a page: the lit colour,
#: its alpha times the coverage. A modulating environment would keep the
#: fragment's alpha, since the environment's table goes by the page's base
#: format (red).
COVERAGE_COLOUR = TextureCombine(TextureFunction.REPLACE, (TextureSource.PRIMARY_COLOR,))
COVERAGE_ALPHA = TextureCombine(TextureFunction.MODULATE, (TextureSource.PRIMARY_COLOR, TextureSource.TEXTURE))


class _Drawn:
    """The quads of a layout's lines on one atlas page: the page, the vertex
    count and the position, normal and texture coordinate buffers. The vertex
    array drawing them is kept on it."""

    def __init__(self, page: int, count: int, buffers: tuple[Any, Any, Any]) -> None:
        self.page = page
        self.count = count
        self.buffers = buffers
        #: What a draw from a record makes of it (:mod:`OpenGLContext.passes.textdraw`): the arrays, the draw and the programs it was checked against.
        self.arrays: Any = None
        self.draw_call: Any = None
        self.vertex_array: Any = None
        self.checked: set[Any] = set()


class TextAtlas:
    """One GL context's atlas of drawn lines: where each is, and the page textures"""

    def __init__(self, page_size: int = PAGE_SIZE) -> None:
        self.packing = SnippetAtlas(page_size)
        self.page_size = page_size
        self.textures: list[resources.TextureObject] = []
        self.layouts: OrderedDict[tuple[Any, ...], list[_Drawn]] = OrderedDict()
        self._frame: Optional[int] = None

    def begin(self, frame: Optional[int]) -> None:
        """Mark what is asked for from now on as used in `frame`"""
        if frame is not None and frame != self._frame:
            self._frame = frame
            self.packing.tick()

    def lease(self, pages: Iterable[int]) -> tuple[tuple[int, Any], ...]:
        """The atlas pages `pages` as they are now, for :meth:`renew`"""
        return self.packing.lease(pages)

    def renew(self, lease: tuple[tuple[int, Any], ...]) -> bool:
        """Mark the leased pages used in this frame; False where one was cleared since"""
        return self.packing.renew(lease)

    def snippet(self, face: pillowtext.Face, text: str, em: float
                ) -> Optional[tuple[Placement, Any]]:
        """Where `text`, drawn from `face` at an `em` pixel em, is, and its ink
        box in ems; None for text with no ink"""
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
        self._upload(placed, line.image)
        return placed, box

    def page_texture(self, page: int) -> resources.TextureObject:
        """The texture of `page`, made the first time it is asked for"""
        while len(self.textures) <= page:
            made = resources.new_texture()
            made.specify(self.page_size, self.page_size, TextureFormat.R8_UNORM)
            made.set_sampling(PAGE_SAMPLING)
            # White, with the coverage as alpha
            made.set_swizzle(Swizzle.ONE, Swizzle.ONE, Swizzle.ONE, Swizzle.RED)
            self.textures.append(made)
        return self.textures[page]

    def texture(self, page: int) -> int:
        """The GL name of the texture of `page`, made the first time it is asked for"""
        return self.page_texture(page).id

    def _upload(self, placed: Placement, image: Any) -> None:
        # Bottom row first, so (u0, v0) is the image's lower left
        coverage = np.ascontiguousarray(np.asarray(image.getchannel('A'))[::-1])
        self.page_texture(placed.page).write(coverage[..., None], placed.x, placed.y)

    def release(self) -> None:
        """Delete the page textures, in the context that made them"""
        for page in self.textures:
            page.delete()
        self.forget()

    def forget(self) -> None:
        """Let go of the page textures without deleting them, for a context that cannot be made current"""
        self.textures = []


#: Each GL context's atlas.
_ATLASES: dict[Optional[contextresources.ContextKey], TextAtlas] = {}


@contextresources.on_context_lost
def _drop_context_atlas() -> None:
    """Forget the atlas of the context now being destroyed, deleting its textures where that context is current"""
    atlas = _ATLASES.pop(contextresources.context_key(), None)
    if atlas is not None:
        if contextresources.deletable():
            atlas.release()
        else:
            atlas.forget()


def text_atlas() -> TextAtlas:
    """The current GL context's atlas"""
    key = contextresources.context_key()
    found = _ATLASES.get(key)
    if found is None:
        found = _ATLASES[key] = TextAtlas()
    return found


class PillowLine:
    """A line of text: its characters, how far it advances and its height"""

    def __init__(self, base: str, width: float, height: float) -> None:
        self.base = base
        self.width = width
        self.height = height


class PillowTextFont(font.Font):
    """Text drawn by Pillow from the face a FontStyle names, through the atlas"""

    format = 'texture'
    shader_compatible = True

    def __init__(self, fontStyle: Any, face: pillowtext.Face) -> None:
        self.fontStyle = fontStyle
        self.face = face
        self.size = float(getattr(fontStyle, 'size', 1.0) or 1.0)

    def lineHeight(self, mode: Any = None) -> float:
        """The distance between baselines before spacing: the fontStyle's size"""
        return self.size

    def toLines(self, value: bytes | str, mode: Any = None) -> list[Any]:
        """The lines of `value`, each measured with the face's kerning"""
        text = self.normalise(value)
        return [PillowLine(line, pillowtext.advance(self.face, line, self.size), self.size)
                for line in (part.expandtabs(4) for part in text.split('\n'))]

    def render(self, lines: Any, fontStyle: Any = None, mode: Any = None) -> Any:
        """Draw `lines` laid out by `fontStyle` in the pass `mode`"""
        if isinstance(lines, (bytes, str)):
            lines = self.toLines(lines, mode=mode)
        if fontStyle is None:
            fontStyle = self.fontStyle
        if mode is None or getattr(mode, 'shadow_pass', False):
            return 1
        shader = getattr(mode, 'shader_program', None)
        if not getattr(mode, 'shader_mode', False):
            shader = None
        elif shader is None or not getattr(shader, 'program', None):
            return 1
        atlas = text_atlas()
        frame = getattr(getattr(mode, 'frameState', None), 'number', None)
        atlas.begin(frame)
        em = pillowtext.em_pixels(self._on_screen(mode) * self.size)
        placed = self.placed(atlas, lines, fontStyle, em, mode)
        if not placed:
            return 1
        visible = getattr(mode, 'visible', True)
        if shader is None:
            self._draw_fixed(atlas, placed, visible)
            return 1
        for drawn in self._buffers(atlas, placed):
            if visible:
                shader.bind_coverage(atlas.texture(drawn.page))
            self._draw(mode, drawn)
        if visible:
            shader.release_coverage()
        return 1

    def placed(self, atlas: TextAtlas, lines: Any, fontStyle: Any, em: float, mode: Any
               ) -> list[tuple[Placement, Any, float, float]]:
        """Each of `lines` with ink, as `(place in the atlas, ink box in ems, x, y)`, drawn into the atlas at an `em` pixel em where it is not there"""
        found = []
        for line, x, y in self.layout(lines, fontStyle, mode=mode):
            snippet = atlas.snippet(self.face, line.base, em)
            if snippet is not None:
                found.append((snippet[0], snippet[1], x, y))
        return found

    def drawn_pages(self, atlas: TextAtlas, lines: Any, fontStyle: Any, em: float, mode: Any) -> list[_Drawn]:
        """The quads of `lines` laid out by `fontStyle` at an `em` pixel em, for each atlas page they are on; none for lines with no ink"""
        placed = self.placed(atlas, lines, fontStyle, em, mode)
        return self._buffers(atlas, placed) if placed else []

    def _draw_fixed(self, atlas: TextAtlas, placed: list[tuple[Placement, Any, float, float]],
                    visible: bool) -> None:
        """Draw `placed` lines through the fixed-function pipeline, the
        page's coverage as the lit colour's alpha"""
        compat = render_compat.current()
        if visible:
            resources.set_fixed_function_texturing(TextureKind.TEXTURE_2D, True)
            compat.set_texture_combiners(COVERAGE_COLOUR, COVERAGE_ALPHA)
        try:
            compat.set_normal(0.0, 0.0, 1.0)
            for where, (left, right, bottom, top), x, y in placed:
                if visible:
                    atlas.page_texture(where.page).bind()
                u0, v0, u1, v1 = where.texcoords(atlas.page_size)
                corners = ((left, bottom, u0, v0), (right, bottom, u1, v0),
                           (right, top, u1, v1), (left, top, u0, v1))
                compat.draw_immediate(
                    Primitive.QUADS,
                    [(x + cx * self.size, y + cy * self.size, 0.0) for cx, cy, _u, _v in corners],
                    texcoords=[(u, v) for _cx, _cy, u, v in corners])
        finally:
            if visible:
                compat.reset_texture_environment()
                if atlas.textures:
                    atlas.textures[0].unbind()
                resources.set_fixed_function_texturing(TextureKind.TEXTURE_2D, False)

    @staticmethod
    def on_screen_in_run(records: Any, row: int, projection: Any, height: float) -> float:
        """Pixels per unit of the node's coordinates at its origin, for the draw that is the `row` of the run's `records`

        The draws of the run share one product for their size on screen.
        """
        table = records.derived('pixels_per_unit', (projection, height), functools.partial(
            pillowtext.pixels_per_unit_stack, records.exact, projection, height))
        return float(table[row])

    def _on_screen(self, mode: Any) -> float:
        """Pixels per unit of the node's coordinates at its origin"""
        viewport = getattr(mode, 'getViewport', None)
        height = float(output_viewport(mode)[3]) if callable(viewport) else float(render_state.cache().viewport()[3])
        if getattr(mode, 'shader_mode', False):
            projection = mode.getProjection()
            records = getattr(getattr(mode, 'shader_program', None), '_draw_records', None)
            row = None if records is None else records.row_of(mode.matrix)
            if records is not None and row is not None:
                return self.on_screen_in_run(records, row, projection, height)
            return pillowtext.pixels_per_unit(mode.matrix, projection, height)
        # The fixed-function stacks; read back column by column, which is
        # the engine's row-vector order
        compat = render_compat.of_mode(mode)
        return pillowtext.pixels_per_unit(compat.get_matrix(MatrixStack.MODELVIEW),
                                          compat.get_matrix(MatrixStack.PROJECTION), height)

    def _buffers(self, atlas: TextAtlas, placed: list[tuple[Placement, Any, float, float]]
                 ) -> list[_Drawn]:
        """For each page `placed` lines are on, its vertex count and buffers,
        kept while the lines and their places are the same"""
        key = (self.size,) + tuple((p, x, y) for p, _box, x, y in placed)
        found = atlas.layouts.get(key)
        if found is not None:
            atlas.layouts.move_to_end(key)
            return found
        by_page: dict[int, list[tuple[Placement, Any, float, float]]] = {}
        for each in placed:
            by_page.setdefault(each[0].page, []).append(each)
        made = []
        for page, quads in by_page.items():
            positions, texcoords = [], []
            for where, (left, right, bottom, top), x, y in quads:
                u0, v0, u1, v1 = where.texcoords(atlas.page_size)
                corners = [(left, bottom, u0, v0), (right, bottom, u1, v0),
                           (right, top, u1, v1), (left, top, u0, v1)]
                for index in (0, 1, 2, 0, 2, 3):
                    cx, cy, u, v = corners[index]
                    positions.append((x + cx * self.size, y + cy * self.size, 0.0))
                    texcoords.append((u, v))
            count = len(positions)
            buffers = (resources.array_buffer(np.array(positions, 'f')),
                       resources.array_buffer(np.tile(np.array((0.0, 0.0, 1.0), 'f'), (count, 1))),
                       resources.array_buffer(np.array(texcoords, 'f')))
            made.append(_Drawn(page, count, buffers))
        atlas.layouts[key] = made
        while len(atlas.layouts) > KEPT_LAYOUTS:
            atlas.layouts.popitem(last=False)
        return made

    @staticmethod
    def _draw(mode: Any, drawn: _Drawn) -> None:
        from OpenGLContext.scenegraph.geometryarrays import (  # noqa: PLC0415 imports GL state helpers
            GeometryArrays, render_geometry,
        )
        positions, normals, texcoords = drawn.buffers
        render_geometry(mode, GeometryArrays.separate(
            count=drawn.count, positions=positions, normals=normals, texcoords=texcoords,
        ), owner=drawn, where='PillowTextFont', solid=False)


class _PillowTextProvider(fontprovider.TTFFontProvider):
    """Makes a PillowTextFont for each FontStyle's face and size"""

    format = 'texture'
    shader_compatible = True

    def key(self, fontStyle: Any = None) -> Any:
        """The face and size a FontStyle names, and the FontLibrary files its families are"""
        if not fontStyle:
            return None
        from OpenGLContext.scenegraph.text import fontlibrary  # noqa: PLC0415 fontlibrary imports the context
        return (tuple(getattr(fontStyle, 'family', ()) or ()),
                str(getattr(fontStyle, 'style', '') or ''),
                float(getattr(fontStyle, 'size', 1.0) or 1.0),
                fontlibrary.key(fontStyle))

    def create(self, fontStyle: Any, mode: Any = None) -> Any:
        """A new font for `fontStyle`"""
        made = PillowTextFont(fontStyle, pillowtext.face(fontStyle, mode))
        self.addFont(fontStyle, made)
        return made


PillowTextProvider = _PillowTextProvider()
PillowTextProvider.registerProvider(PillowTextProvider)
