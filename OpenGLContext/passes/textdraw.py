"""A Text node drawn from a record: its layout kept until what it was made from changes, and its quads drawn from vertex
arrays kept with it

The ``texture`` font draws a quad over each line's ink, one draw for each atlas page the lines are on
(:mod:`OpenGLContext.scenegraph.text.pillowfont`). Laying the lines out, finding each in the atlas and
making the buffers asked the same questions of the same text every frame. A :class:`TextDraw` keeps the
quads for the pixel em the text is drawn at (a step of the square root of two over its size on screen) and
the pages of the atlas they are on, and asks the atlas to keep those pages (``SnippetAtlas.renew``)
instead of finding each line. A change of the text, of the font style or of the font arriving makes the
layout again, and so does a size on screen that reaches another pixel em.

A draw sets the lit program up from the shape's look as a shape drawn through ``Shape.Render`` is set up,
with the alpha mode blended and the page of coverage as the only map, binds each page where the unit does
not hold it, and draws. The material's own maps are set up again by the next shape that is not text
(:data:`~OpenGLContext.passes.selfdraw.COVERAGE`).
"""
from __future__ import annotations

import functools
import weakref
from typing import Any, Optional

from OpenGLContext.passes import selfdraw, shapedraw
from OpenGLContext.passes.drawingsize import output_viewport
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.device import CullMode, PrimitiveTopology
from OpenGLContext.scenegraph.text import pillowfont, pillowtext

__all__ = ['TextDraw', 'text_draw']


class TextDraw(selfdraw.OwnDraw):
    """The lit pass's draw of one Text node's lines through the atlas of drawn lines

    ``look``, ``fit`` and ``state`` are those of the shape's record with the alpha mode blended and the
    page of coverage as the base colour map, so the uniforms they set are what drawing a page leaves.

    The shape and its :class:`~OpenGLContext.passes.shapedraw.ShapeDraw` are held weakly: this draw is held by
    that ``ShapeDraw``, which is held by the cache entry of the shape.
    """

    __slots__ = ('_shape', '_shape_draw', 'atlas', 'data', 'drawn', 'em', 'fit', 'font', 'geometry', 'holder', 'lease',
                 'lines', 'look', 'on_screen', 'state', 'style')

    attribute = 'program'
    phase = selfdraw.COVERAGE

    def __init__(self, geometry: Any, shape: Any, shape_draw: Any, look: Any, fit: Any, state: Any,
                 data: Any, mode: Any) -> None:
        self.geometry = geometry
        self._shape = weakref.ref(shape)
        self._shape_draw = weakref.ref(shape_draw)
        self.look = look
        self.fit = fit
        self.state = state
        self.style = geometry.effectiveFontStyle()
        #: The atlas of the context the text is drawn in, which lasts as long as its cache does.
        self.atlas: Any = pillowfont.text_atlas()
        self.drawn: Optional[list[pillowfont._Drawn]] = None
        self.lease: tuple[tuple[int, Any], ...] = ()
        self.em = 0.0
        self.on_screen = -1.0
        self.data: Any = None
        self.holder: Any = None
        self.font: Any = None
        self.lines: Any = None
        self.remade(data, mode)

    @property
    def shape(self) -> Any:
        """The shape whose Text node this draws"""
        return self._shape()

    @property
    def shape_draw(self) -> Any:
        """The :class:`~OpenGLContext.passes.shapedraw.ShapeDraw` holding this draw"""
        return self._shape_draw()

    def remade(self, data: Any, mode: Any) -> None:
        """Take the provider, font and lines a compile of the text made, and keep no layout of an earlier one"""
        self.data = data
        self.holder = mode.context.cache.getHolder(self.geometry)
        _provider, self.font, self.lines = data
        self.drawn = None

    def draw(self, shader: Any, program: int, mode: Any, front: Any, row: int) -> None:
        # The compile's holder is cleared when the text, its font style or its font library changes.
        if self.holder.data is not self.data:
            data = mode.context.cache.getData(self.geometry) or self.geometry.compile(mode=mode)
            self.remade(data, mode)
        font = self.font
        if not isinstance(font, pillowfont.PillowTextFont) or not self.lines:
            if shader.configure_look(self.shape, mode):
                self.geometry.render(textured=True, mode=mode)
            return
        atlas = self.atlas
        atlas.begin(getattr(getattr(mode, 'frameState', None), 'number', None))
        drawn = self._pages(atlas, font, mode, font.on_screen_in_run(
            shader._draw_records, row, mode.projection, float(output_viewport(mode)[3])))  # noqa: SLF001 the run's records
        if not drawn:
            return
        shader.set_up_draw(self._shape_draw(), self.look, self.fit, self.state, mode)
        shader.pipeline.set_cull(CullMode.NONE, front)
        for page in drawn:
            shader.bind_coverage_page(atlas.texture(page.page))
            shader.bind_own_vertex_array(self._vertex_array(page, shader, program, mode))
            page.draw_call()

    def _pages(self, atlas: Any, font: Any, mode: Any, on_screen: float) -> list[Any]:
        """The quads of each atlas page the lines are on, as they were laid out where the pixel em and the pages are
        those still held
        """
        kept: Optional[list[Any]] = self.drawn
        em = 0.0
        if kept is not None and atlas.renew(self.lease):
            if on_screen == self.on_screen:
                return kept
            em = pillowtext.em_pixels(on_screen * font.size)
            if em == self.em:
                self.on_screen = on_screen
                return kept
        else:
            em = pillowtext.em_pixels(on_screen * font.size)
        drawn: list[Any] = font.drawn_pages(atlas, self.lines, self.style, em, mode)
        self.drawn, self.em, self.on_screen = drawn, em, on_screen
        self.lease = atlas.lease(page.page for page in drawn)
        return drawn

    @staticmethod
    def _vertex_array(page: Any, shader: Any, program: int, mode: Any) -> Any:
        """The vertex array of ``page``'s quads, made with the first draw of it, and checked once for each program that
        draws it
        """
        from OpenGLContext.scenegraph.geometryarrays import (  # noqa: PLC0415 imports GL state helpers
            GeometryArrays, bind_geometry, report_missing_inputs,
        )
        if page.draw_call is None:
            positions, normals, texcoords = page.buffers
            page.arrays = GeometryArrays.separate(
                count=page.count, positions=positions, normals=normals, texcoords=texcoords)
            page.vertex_array = bind_geometry(page.arrays, owner=page, program=program)
            page.draw_call = functools.partial(
                render_backend.current_gl().draw_arrays, PrimitiveTopology.TRIANGLE_LIST, page.count)
        if program not in page.checked:
            page.checked.add(program)
            report_missing_inputs(program, page.arrays, shader.required_inputs(program),
                                  mode=mode, node=page, where='PillowTextFont')
        return page.vertex_array


def text_draw(geometry: Any, shape: Any, mode: Any, draw: Any) -> Optional[TextDraw]:
    """The :class:`TextDraw` of ``shape``, whose geometry is the Text node ``geometry`` and whose record is ``draw``;
    None where the text is drawn through ``Text.render``

    Those are a text of a font that is not the ``texture`` font, a screen-space text, and one the shape's
    record leaves to ``Shape.Render``.
    """
    shader = getattr(mode, 'shader_program', None)
    look = draw.look
    if shader is None or look is None or not getattr(mode, 'shader_mode', False) or not shader.program:
        return None
    data = mode.context.cache.getData(geometry) or geometry.compile(mode=mode)
    provider, font, lines = data
    if not (provider and font and lines) or not isinstance(font, pillowfont.PillowTextFont):
        return None
    if getattr(geometry.effectiveFontStyle(), 'screen', False):
        return None
    fit = draw.fit(shader.texture_units, functools.partial(shader.make_fit, draw, mode, False, None))
    if fit is None:
        return None
    from OpenGLContext.passes import pbrpass  # noqa: PLC0415 pbrpass imports the scenegraph
    code = pbrpass._ALPHA_MODES['BLEND']  # noqa: SLF001 the pass's own code for blended
    blended = look.with_alpha_code(code)
    sampled = fit._replace(sampled=pbrpass.PBR_TEXTURE_BITS['baseColor'])
    return TextDraw(geometry, shape, draw, blended, sampled, shapedraw.state_of(blended, sampled, False), data, mode)
