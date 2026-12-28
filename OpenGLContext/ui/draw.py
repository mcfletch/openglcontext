"""Drawing the overlay: one small program, one batch, as few draws as possible.

Everything an overlay puts on screen is a coloured quad, textured or not -- a
panel's fill, a button's frame, a nine-slice from a game's artwork, a glyph from
the shader font's atlas.  So there is one program here that draws exactly that,
and the widgets describe themselves to it through :meth:`Widget.paint` rather
than any of them knowing what GL is.

Quads accumulate into one buffer and are flushed only when the state that
cannot vary per vertex changes: the texture, the blend mode (the focus glow is
additive) and the scissor rectangle (a scroll viewport clips with one).  A
whole settings page is normally two or three draws.

The alpha-mask flag *is* per vertex, so text and frames batch together whenever
they share a texture: the font atlas carries coverage in its alpha channel,
while a skin's artwork is modulated in full colour.

Round shapes -- the knob of a switch, the ends of its track -- come from one
small disc generated here at start-up rather than from artwork.  A game that
ships no assets at all still gets a switch with round ends, and the shape stays
smooth at any interface scale because it is sampled, not rasterised into a
fixed-size image.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from typing import Any, Optional

from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import CullMode, DepthState, PrimitiveTopology
from OpenGLContext.render.state import BLEND_ADDITIVE, BLEND_ALPHA
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import blocks, programs, resources, uniforms
from OpenGLContext.render.device import (
    BufferHint, BufferUsage, FilterMode, MipmapMode, SamplerDescription, TextureFormat, TextureKind,
    VertexAttribute, VertexFormat, VertexLayout, WrapMode,
)

import numpy as np

from OpenGLContext.ui.geometry import Rect
from OpenGLContext.ui.pictures import PictureCache
from OpenGLContext.render import draws

log = logging.getLogger(__name__)

__all__ = ['DISC_SIZE', 'STRIDE', 'OverlayRenderer', 'disc_coverage']

#: Floats per vertex: x, y, u, v, r, g, b, a, mask.
STRIDE = 9
#: How many lines of text keep their vertices from one frame to the next.
LINE_CACHE = 256
#: How many bytes of lines of text kept where they were drawn.
PLACED_BYTES = 8 << 20
#: How many sets of strokes keep the quads of their lines.
STROKE_CACHE = 16
#: The batch's vertex buffer: position, texture coordinate, colour and mask, at the shader's locations.
_LAYOUT = VertexLayout(STRIDE * 4, (
    VertexAttribute(VertexFormat.FLOAT32X2, 0, 0),
    VertexAttribute(VertexFormat.FLOAT32X2, 8, 1),
    VertexAttribute(VertexFormat.FLOAT32X4, 16, 2),
    VertexAttribute(VertexFormat.FLOAT32, 32, 3),
))
#: A picture is clamped, not repeated: a nine-slice edge sampled past its border would otherwise wrap
#: round and show the opposite corner.
_PICTURE_SAMPLING = SamplerDescription(
    FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE)
#: Side of the generated disc texture.  Large enough that a knob drawn at any
#: interface scale samples it up rather than down, small enough to be free.
DISC_SIZE = 64

_VERTEX = """#version 330 core
layout(location = 0) in vec2 aPosition;   // pixels, bottom-left origin
layout(location = 1) in vec2 aTexCoord;
layout(location = 2) in vec4 aColor;
layout(location = 3) in float aMask;      // 1 = sample alpha only (glyphs)
layout(std140) uniform OverlayBlock {
    vec2 viewport;
};
out vec2 vTexCoord;
out vec4 vColor;
out float vMask;
void main(){
    vTexCoord = aTexCoord;
    vColor = aColor;
    vMask = aMask;
    gl_Position = vec4(aPosition / viewport * 2.0 - 1.0, 0.0, 1.0);
}"""

_FRAGMENT = """#version 330 core
in vec2 vTexCoord;
in vec4 vColor;
in float vMask;
uniform sampler2D image;
out vec4 fragColor;
void main(){
    vec4 texel = texture(image, vTexCoord);
    // A glyph carries coverage in alpha only; artwork modulates in full colour.
    fragColor = mix(vColor * texel, vec4(vColor.rgb, vColor.a * texel.a), vMask);
}"""


def _rgba(colour: Any) -> tuple[float, float, float, float]:
    """Four floats from a colour field, tolerating a three-component one.

    Asked once per quad and once per glyph, so a whole overlay asks it thousands
    of times a frame for a handful of distinct colours. The common shapes -- a
    plain three- or four-tuple of numbers -- are unpacked directly; anything
    else (a VRML colour field, a numpy row) goes the general way.
    """
    if type(colour) is tuple:
        if len(colour) == 4:
            return colour
        if len(colour) == 3:
            return (colour[0], colour[1], colour[2], 1.0)
    values = [float(component) for component in colour]
    while len(values) < 4:
        values.append(1.0)
    return (values[0], values[1], values[2], values[3])


def disc_coverage(size: int) -> bytes:
    """A white RGBA square whose alpha is the coverage of an inscribed circle.

    The edge is softened over a couple of texels so the shape stays clean when
    it is sampled up to a knob several times this size, which is what a 4K
    display asks for.
    """
    centre = (size - 1) / 2.0
    radius = size / 2.0
    rows, columns = np.mgrid[0:size, 0:size]
    distance = np.hypot(columns - centre, rows - centre)
    softness = max(1.0, size / 32.0)
    alpha = np.clip((radius - distance) / softness, 0.0, 1.0)
    image = np.empty((size, size, 4), dtype=np.uint8)
    image[..., :3] = 255
    image[..., 3] = (alpha * 255).astype(np.uint8)
    return image.tobytes()


class OverlayRenderer:
    """Draws an overlay stack with one program and one vertex buffer."""

    #: The rendering API this renderer draws with.
    api = 'gl'
    #: Blend modes a quad can be drawn in.
    BLEND, ADD = 'blend', 'add'

    def __init__(self, font_size: int = 16) -> None:
        self.font_size = font_size
        self.metrics: Any = None
        self.skin: Any = None
        self._program: Any = None
        #: The pipeline state cache of the context the overlay draws in, found at :meth:`begin`.
        self._pipeline: Any = None
        self._block = uniforms.BlockState(blocks.OVERLAY)
        self._vao: Any = None
        self._vbo: Any = None
        #: The calls of the backend the frame draws with, resolved once a frame.
        self._bind_texture: Any = None
        self._white: Any = None
        self._disc: Any = None
        self._text: Any = None
        self._pictures = PictureCache(upload=self._uploadTexture,
                                      delete=self._deleteTexture)
        self._vertices: list[float] = []
        #: Arrays gathered ahead of ``_vertices`` in the batch, in the order drawn: the lines of text, each a cached shape moved to where it is drawn.
        self._gathered_arrays: list[np.ndarray] = []
        #: The vertices of the lines last drawn by :meth:`segments`, each with the strokes, the width and the colour they are of, the newest last.
        self._strokes: list[tuple[Any, float, tuple[float, float, float, float], np.ndarray]] = []
        #: The vertices of a line of text at the origin, by the line, its colour and the size of a cell, least recently used last.
        self._lines: dict[tuple[Any, ...], np.ndarray] = {}
        #: The same moved to where it was last drawn, by the line and the place, within :data:`PLACED_BYTES`, least recently used last.
        self._placed: dict[tuple[Any, ...], np.ndarray] = {}
        self._placed_bytes = 0
        #: Atlas coordinates by character, so the arithmetic behind them runs
        #: once for each character the application ever draws.
        self._glyphs: dict[str, tuple[float, float, float, float]] = {}
        self._texture: Any = None
        self._mode: str = self.BLEND
        self._scissor: Optional[Rect] = None
        #: The session's clock for the frame being drawn; see :meth:`drawTrees`.
        self.now: Optional[float] = None
        self._viewport: tuple[int, int] = (1, 1)

    # -- lifecycle --------------------------------------------------------
    @classmethod
    def forContext(cls, context: Any, font_size: int = 16
                   ) -> Optional['OverlayRenderer']:
        """The renderer for one context, made on first use.

        Per context rather than per process: a GL object belongs to the context
        it was made in, and two windows would otherwise share one buffer id.
        Asking for a different font size re-points the same renderer at another
        atlas rather than building a second one, since the window growing is
        exactly when that happens.
        """
        renderer = getattr(context, '_overlayRenderer', None)
        if renderer is not None and renderer.outlived(context):
            renderer.close()
            renderer = None
        if renderer is None:
            renderer = cls.createFor(context, font_size)
            # A picture finishing on a worker thread is news: a context that
            # only draws when something asks it to would otherwise show it
            # whenever the next unrelated event happened to cause a frame.
            # force=0, because this arrives off the render thread -- it sets
            # the flag and wakes the loop rather than drawing from here.
            renderer.pictures.onReady = lambda: context.triggerRedraw(0)
            context._overlayRenderer = renderer
        elif renderer.font_size != font_size:
            renderer.useFontSize(font_size)
        if not renderer.initialize():
            return None
        return renderer

    @classmethod
    def createFor(cls, context: Any, font_size: int) -> 'OverlayRenderer':
        """The renderer of the API ``context`` draws with: this one for GL, the WebGPU one (:mod:`OpenGLContext.passes.device.overlayrenderer`) for a context with no GL."""
        if getattr(getattr(context, 'windowsystem', None), 'drawsWithGL', True):
            return cls(font_size)
        from OpenGLContext.passes.device.overlayrenderer import DeviceOverlayRenderer

        return DeviceOverlayRenderer(font_size, context.windowsystem.device)

    def outlived(self, context: Any) -> bool:
        """Whether the objects of this renderer belong to a device ``context`` no longer draws on."""
        return False

    def useFontSize(self, font_size: int) -> None:
        """Draw with another atlas from here on.

        The program, buffers and generated textures are unaffected; only the
        glyphs and the measurements taken from them change.
        """
        self.font_size = int(font_size)
        self._text = None
        self.metrics = None

    def initialize(self) -> bool:
        """Build the program, the buffers and the font; False if any refuses.

        The two halves are separate because the font is the one that changes
        while the renderer lives: the window grows, the interface scale with
        it, and another atlas is wanted for GL objects that are still perfectly
        good.
        """
        if self._program is None and not self._buildProgram():
            return False
        return self._text is not None or self._buildFont()

    def _buildProgram(self) -> bool:
        """Compile the shader and make the buffers and generated textures."""
        try:
            self._program = programs.build_program(vertex=_VERTEX, fragment=_FRAGMENT, label='overlay').id
            uniforms.set_sampler_units(self._program, {'image': 0})
            self._vao = resources.create_vertex_array()
            self._vbo = resources.create_buffer(BufferUsage.VERTEX, hint=BufferHint.DYNAMIC)
            self._vao.layout(self._vbo, _LAYOUT)
            self._vao.unbind()
            self._white = self._uploadTexture(1, 1, b'\xff\xff\xff\xff')
            self._disc = self._uploadTexture(DISC_SIZE, DISC_SIZE,
                                             disc_coverage(DISC_SIZE))
        except Exception:                       # pragma: no cover - driver
            log.warning("overlay renderer unavailable", exc_info=True)
            self._discard()
            return False
        return True

    def _buildFont(self) -> bool:
        """Point the renderer at the atlas for its font size, and measure it."""
        from OpenGLContext.scenegraph.text.shadertext import get_text_renderer
        from OpenGLContext.ui.metrics import metrics_for
        try:
            text = get_text_renderer(self.font_size)
            if not text.initialize() or not text.char_width:
                return False
        except Exception:                       # pragma: no cover - driver
            log.warning("overlay font unavailable", exc_info=True)
            return False
        self._text = text
        self.metrics = metrics_for(text)
        return True

    def close(self) -> None:
        """Release the GL objects.  Called when the context goes away.

        Everything made in :meth:`_buildProgram` goes, the program included: a
        driver hands the next window the identifiers the last one gave back,
        and an object still held here would then belong to a context that no
        longer exists.
        """
        self._discard()
        self._pictures.close()

    def _discard(self) -> None:
        """Delete what :meth:`_buildProgram` made, however far it got."""
        if self._program is not None:
            programs.delete_program(self._program)
        self._block.release()
        for owned in (self._vao, self._vbo):
            if owned is not None:
                owned.delete()
        alive = []
        for generated in (self._white, self._disc):
            if generated is not None:
                alive.append(int(generated))
        if alive:
            resources.delete_textures(alive)
        self._vao = self._vbo = self._white = self._program = None
        self._disc = None

    @staticmethod
    def _uploadTexture(width: int, height: int, data: bytes) -> Any:
        """The GL name of a new RGBA picture of ``width`` by ``height`` pixels."""
        texture = resources.new_texture()
        texture.specify(width, height, TextureFormat.RGBA8_UNORM,
                        np.frombuffer(data, dtype=np.uint8).reshape(height, width, 4))
        texture.set_sampling(_PICTURE_SAMPLING)
        texture.unbind()
        return texture.id

    def imageTexture(self, url: str,
                     blocking: bool = True) -> Optional[tuple[Any, int, int]]:
        """A picture's texture, size included, through the picture cache.

        ``url`` is a filesystem path, a ``file:`` URL or an ``http(s)`` URL.

        ``blocking`` is the default because the caller that has always used
        this is a **skin**, whose artwork is a handful of small local files the
        frame asking for them cannot do without.  A gallery passes
        ``blocking=False`` and gets None until the picture has been decoded off
        the render thread -- see :mod:`OpenGLContext.ui.pictures`.

        Returns None when the picture cannot be read, so a missing asset
        degrades to the flat fill rather than taking the frame down.
        """
        return self._pictures.get(url, blocking=blocking)

    @property
    def pictures(self) -> PictureCache:
        """The cache behind :meth:`imageTexture`, for a caller that wants to
        tune the budget or ask what is resident."""
        return self._pictures

    @staticmethod
    def _deleteTexture(texture: Any) -> None:
        resources.delete_textures([int(texture)])

    # -- the batch --------------------------------------------------------
    def _state(self, texture: Any, mode: str) -> None:
        if texture is not self._texture or mode != self._mode:
            self.flush()
            self._texture = texture
            self._mode = mode

    def quad(self, rect: Rect, colour: Any, uv: Sequence[float] = (0, 0, 1, 1),
             texture: Any = None, mask: float = 0.0,
             mode: str = BLEND) -> None:
        """Add one quad to the batch.

        Everything that decides there is nothing to draw is settled *before*
        the batch state is touched.  A transparent colour is ordinary here -- a
        label's colour of ``(0,0,0,0)`` means "use the skin", a skin turns a
        fill off by zeroing its alpha -- and switching texture only to find
        there is nothing to put in it costs two draw calls: one to flush what
        came before, and one to get back to it.
        """
        red, green, blue, alpha = _rgba(colour)
        if rect.empty or alpha <= 0:
            return
        self._state(self._white if texture is None else texture, mode)
        x0, y0 = float(rect.x), float(rect.y)
        x1, y1 = float(rect.right), float(rect.top)
        u0, v0, u1, v1 = (float(value) for value in uv)
        corners = ((x0, y0, u0, v0), (x1, y0, u1, v0), (x1, y1, u1, v1),
                   (x0, y0, u0, v0), (x1, y1, u1, v1), (x0, y1, u0, v1))
        for x, y, u, v in corners:
            self._vertices.extend((x, y, u, v, red, green, blue, alpha, mask))

    def gathered(self) -> Optional[np.ndarray]:
        """The vertices of the batch as one flat array of ``STRIDE`` floats a vertex, in the order drawn, and the batch emptied; None where it was empty."""
        if self._vertices:
            self._gathered_arrays.append(np.array(self._vertices, dtype='f'))
            self._vertices = []
        if not self._gathered_arrays:
            return None
        found = self._gathered_arrays[0] if len(self._gathered_arrays) == 1 else np.concatenate(self._gathered_arrays)
        self._gathered_arrays = []
        return found

    def flush(self) -> None:
        """Draw whatever has accumulated."""
        data = self.gathered()
        if data is None:
            return
        self._vao.bind()
        self._vbo.replace(data)
        self._bind_texture(TextureKind.TEXTURE_2D, self._white if self._texture is None else self._texture, 0)
        self._pipeline.set_blend(BLEND_ADDITIVE if self._mode == self.ADD else BLEND_ALPHA)
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, len(data) // STRIDE)

    # -- primitives the widgets use ---------------------------------------
    def rect(self, rect: Rect, colour: Any) -> None:
        """A flat translucent rectangle."""
        self.quad(rect, colour)

    def segment(self, start: Any, end: Any, width: float, colour: Any) -> None:
        """A thick line between two points, as one quad.

        The only primitive here that is not axis-aligned, and the reason a HUD
        can draw a *route* -- a track map, a compass rose, a trajectory. The
        batch takes raw corners, so a turned quad costs exactly what a straight
        one does.
        """
        red, green, blue, alpha = _rgba(colour)
        if alpha <= 0 or width <= 0:
            return
        x0, y0 = float(start[0]), float(start[1])
        x1, y1 = float(end[0]), float(end[1])
        run, rise = x1 - x0, y1 - y0
        length = math.hypot(run, rise)
        if length < 1e-6:
            return
        # Half a width, across the line: the two sides of the quad.
        across_x = -rise / length * width / 2.0
        across_y = run / length * width / 2.0
        self._state(self._white, self.BLEND)
        corners = ((x0 - across_x, y0 - across_y), (x1 - across_x, y1 - across_y),
                   (x1 + across_x, y1 + across_y), (x0 - across_x, y0 - across_y),
                   (x1 + across_x, y1 + across_y), (x0 + across_x, y0 + across_y))
        for x, y in corners:
            self._vertices.extend((x, y, 0.0, 0.0, red, green, blue, alpha, 0.0))

    def segments(self, strokes: Sequence[Any], width: float, colour: Any) -> None:
        """Many thick lines of one width and colour: a :meth:`segment` for each ``(start, end)`` of ``strokes``.

        The quads are kept for as long as the caller passes the same ``strokes`` object, so a route that stays where it is
        costs a lookup a frame.  A caller whose lines move passes a new sequence and leaves the old one as it was.
        """
        rgba = _rgba(colour)
        if not len(strokes) or rgba[3] <= 0 or width <= 0:
            return
        made = self.stroke_shape(strokes, float(width), rgba)
        if len(made):
            self._state(self._white, self.BLEND)
            self._append(made)

    def stroke_shape(self, strokes: Sequence[Any], width: float, colour: tuple[float, float, float, float]) -> np.ndarray:
        """The vertices of the quads of ``strokes`` as one flat array, kept for the last :data:`STROKE_CACHE` asked for."""
        for index, (held, was_wide, was_coloured, made) in enumerate(self._strokes):
            if held is strokes and was_wide == width and was_coloured == colour:
                self._strokes.append(self._strokes.pop(index))
                return made
        ends = np.asarray(strokes, dtype='d').reshape(-1, 2, 2)
        runs = ends[:, 1] - ends[:, 0]
        lengths = np.hypot(runs[:, 0], runs[:, 1])
        drawn = lengths >= 1e-6
        ends, runs, lengths = ends[drawn], runs[drawn], lengths[drawn]
        # Half a width, across each line: the two sides of its quad.
        across = np.stack([-runs[:, 1], runs[:, 0]], axis=1) / lengths[:, None] * (width / 2.0)
        start, end = ends[:, 0], ends[:, 1]
        vertices = np.zeros((len(ends), 6, STRIDE), dtype='f')
        vertices[:, :, :2] = np.stack([start - across, end - across, end + across, start - across, end + across, start + across], axis=1)
        vertices[:, :, 4:8] = colour
        found: np.ndarray = vertices.reshape(-1)
        self._strokes.append((strokes, width, colour, found))
        del self._strokes[:-STROKE_CACHE]
        return found

    def _append(self, vertices: np.ndarray) -> None:
        """Add an array of vertices to the batch, after those in it."""
        if self._vertices:
            self._gathered_arrays.append(np.array(self._vertices, dtype='f'))
            self._vertices = []
        self._gathered_arrays.append(vertices)

    def glow(self, rect: Rect, colour: Any) -> None:
        """The focus ring: additive, and outside the widget's own rectangle."""
        self.quad(rect, colour, mode=self.ADD)

    def disc(self, rect: Rect, colour: Any) -> None:
        """A circle inscribed in a rectangle -- a switch's knob."""
        if rect.empty:
            return
        self.quad(rect, colour, (0, 0, 1, 1), texture=self._disc, mask=1.0)

    def pill(self, rect: Rect, colour: Any) -> None:
        """A rectangle with semicircular ends -- a switch's track.

        Three quads off the one disc: its left half, its right half, and a
        single column from its middle stretched across the straight part.  That
        column is opaque except where the circle's top and bottom edges fall,
        which is exactly the antialiasing the straight edges want, and using
        the same texture keeps the whole switch in the same batch as the text
        around it.
        """
        if rect.empty:
            return
        radius = min(rect.height // 2, rect.width // 2)
        if radius <= 0:
            self.rect(rect, colour)
            return
        self.quad(Rect(rect.x, rect.y, radius, rect.height), colour,
                  (0, 0, 0.5, 1), texture=self._disc, mask=1.0)
        self.quad(Rect(rect.right - radius, rect.y, radius, rect.height),
                  colour, (0.5, 0, 1, 1), texture=self._disc, mask=1.0)
        middle = Rect(rect.x + radius, rect.y,
                      rect.width - radius * 2, rect.height)
        self.quad(middle, colour, (0.5, 0, 0.5, 1), texture=self._disc,
                  mask=1.0)

    def border(self, rect: Rect, colour: Any, width: int = 1) -> None:
        """A hairline frame, drawn as four thin rectangles."""
        if width <= 0 or rect.empty:
            return
        self.rect(Rect(rect.x, rect.y, rect.width, width), colour)
        self.rect(Rect(rect.x, rect.top - width, rect.width, width), colour)
        self.rect(Rect(rect.x, rect.y, width, rect.height), colour)
        self.rect(Rect(rect.right - width, rect.y, width, rect.height), colour)

    def frame(self, rect: Rect, colour: Any, image: Any = None) -> None:
        """A widget's body: its artwork if it has any, else a flat fill.

        ``image`` is an unset ``SFNode`` as readily as a real one, and both mean
        "no artwork" -- so the check is here rather than at each of the dozen
        call sites, none of which should have to know how a node spells absent.
        """
        if image and self.ninepatch(rect, image):
            return
        self.rect(rect, colour)

    def ninepatch(self, rect: Rect, image: Any) -> bool:
        """Draw a nine-slice into a rectangle.  False if it cannot be drawn.

        Four corners at their own size, four edges stretched along one axis and
        the centre stretched along both -- which is what lets one button image
        serve every button width instead of one image per label.
        """
        urls = [str(url) for url in getattr(image, 'url', ()) if url]
        if not urls or rect.empty:
            return False
        # The list is alternatives, tried in order, as an MFString ``url`` is
        # everywhere else in the system: a skin naming a fallback gets it.
        entry = None
        for url in urls:
            entry = self.imageTexture(url)
            if entry is not None:
                break
        if entry is None:
            return False
        texture, source_w, source_h = entry
        left, top, right, bottom = image.borders()
        # A border wider than the destination would make the middle negative,
        # so the corners are squeezed to fit rather than overlapping.
        left, right = self._fit(left, right, rect.width)
        top, bottom = self._fit(top, bottom, rect.height)
        columns = self._spans(rect.x, rect.width, left, right, source_w, 0)
        rows = self._spans(rect.y, rect.height, bottom, top, source_h, 1)
        tint = _rgba(image.tint)
        for x, width, u0, u1 in columns:
            for y, height, v0, v1 in rows:
                self.quad(Rect(x, y, width, height), tint, (u0, v0, u1, v1),
                          texture=texture)
        return True

    @staticmethod
    def _fit(near: int, far: int, available: int) -> tuple[int, int]:
        total = near + far
        if total <= available or total <= 0:
            return (near, far)
        return (near * available // total, far * available // total)

    @staticmethod
    def _spans(start: int, extent: int, near: int, far: int, source: int,
               flip: int) -> list[tuple[int, int, float, float]]:
        """Three (offset, size, uv near, uv far) runs along one axis.

        ``flip`` is set for the vertical axis, where the image's first row is
        the top but the screen's first pixel is the bottom.
        """
        middle = max(0, extent - near - far)
        sizes = [near, middle, far]
        source_sizes = [near, max(0, source - near - far), far]
        spans = []
        offset = start
        source_offset = 0
        for size, source_size in zip(sizes, source_sizes, strict=True):
            if size > 0 and source:
                low = source_offset / float(source)
                high = (source_offset + source_size) / float(source)
                if flip:
                    spans.append((offset, size, 1.0 - low, 1.0 - high))
                else:
                    spans.append((offset, size, low, high))
            offset += size
            source_offset += source_size
        return spans

    def _glyphUV(self, character: str) -> tuple[float, float, float, float]:
        """Where one character sits in the atlas, worked out once ever.

        The atlas does not change while it is bound, and the arithmetic behind
        this -- a modulo, a division and four more divisions -- was being done
        per character per frame for text that mostly says the same thing from
        one frame to the next.
        """
        found = self._glyphs.get(character)
        if found is not None:
            return found
        u0, v0, u1, v1 = (float(value)
                          for value in self._text.glyph_uv(character))
        self._glyphs[character] = made = (u0, v0, u1, v1)
        return made

    def text(self, text: str, x: int, y: int, colour: Any) -> None:
        """One line of text, with ``y`` the bottom of the character cell.

        The vertices are emitted here rather than through :meth:`quad` per
        character.  Everything that method decides -- the colour as four floats,
        whether the cell can hold anything, which texture and blend mode the
        batch is in -- is the *same answer* for every character of a line, and
        asking it per character was most of what drawing an overlay cost: a
        screenful of text is a few hundred of them, every frame.
        """
        if not text or self._text is None:
            return
        red, green, blue, alpha = _rgba(colour)
        if alpha <= 0:
            return
        char_w = float(self._text.char_width)
        char_h = float(self._text.char_height)
        if char_w <= 0 or char_h <= 0:
            return
        self._state(self._text.texture, self.BLEND)
        key = (text, red, green, blue, alpha, char_w, char_h)
        placed_key = (key, x, y)
        placed = self._placed.pop(placed_key, None)
        if placed is None:
            shape = self._lines.pop(key, None)
            if shape is None:
                shape = self._lineShape(text, (red, green, blue, alpha), char_w, char_h)
                if len(self._lines) >= LINE_CACHE:
                    del self._lines[next(iter(self._lines))]
            self._lines[key] = shape
            placed = (shape.reshape(-1, STRIDE) + np.array((x, y, 0, 0, 0, 0, 0, 0, 0), dtype='f')).reshape(-1)
            self._placed_bytes += placed.nbytes
            while self._placed and self._placed_bytes > PLACED_BYTES:
                self._placed_bytes -= self._placed.pop(next(iter(self._placed))).nbytes
        self._placed[placed_key] = placed
        self._append(placed)

    def _lineShape(self, text: str, colour: tuple[float, float, float, float], char_w: float, char_h: float) -> np.ndarray:
        """The vertices of ``text`` with the lower left of its first cell at the origin; the line moved by an offset is where it is drawn."""
        red, green, blue, alpha = colour
        vertices: list[float] = []
        uv = self._glyphUV
        cursor = 0.0
        for character in text:
            u0, v0, u1, v1 = uv(character)
            right = cursor + char_w
            vertices.extend((
                cursor, 0.0, u0, v0, red, green, blue, alpha, 1.0,
                right, 0.0, u1, v0, red, green, blue, alpha, 1.0,
                right, char_h, u1, v1, red, green, blue, alpha, 1.0,
                cursor, 0.0, u0, v0, red, green, blue, alpha, 1.0,
                right, char_h, u1, v1, red, green, blue, alpha, 1.0,
                cursor, char_h, u0, v1, red, green, blue, alpha, 1.0,
            ))
            cursor = right
        return np.array(vertices, dtype='f')

    def textIn(self, rect: Rect, text: str, colour: Any, align: str = 'left',
               pad: int = 0) -> None:
        """One line of text placed in a rectangle, centred vertically."""
        if not text:
            return
        width = self.metrics.text_width(text)
        if align == 'center':
            x = rect.x + (rect.width - width) // 2
        elif align == 'right':
            x = rect.right - width - pad
        else:
            x = rect.x + pad
        y = rect.y + (rect.height - self.metrics.char_height) // 2
        self.text(text, x, y, colour)

    def lines(self, rect: Rect, lines: Sequence[str], colour: Any,
              align: str = 'left') -> None:
        """Several lines, top-down from the top of the rectangle."""
        top = rect.top - self.metrics.char_height
        for index, line in enumerate(lines):
            row = Rect(rect.x, top - index * self.metrics.line_height,
                       rect.width, self.metrics.char_height)
            if row.top < rect.y:
                break
            self.textIn(row, line, colour, align=align)

    # -- clipping ---------------------------------------------------------
    def pushScissor(self, rect: Rect) -> Optional[Rect]:
        """Clip to a rectangle, intersected with whatever already clips."""
        self.flush()
        previous = self._scissor
        clipped = rect if previous is None else rect.clip(previous)
        self._scissor = clipped
        self._pipeline.set_scissor((clipped.x, clipped.y, clipped.width, clipped.height))
        return previous

    def popScissor(self, previous: Optional[Rect]) -> None:
        """Restore the clip a matching :meth:`pushScissor` returned."""
        self.flush()
        self._scissor = previous
        if previous is None:
            self._pipeline.set_scissor(None)
        else:
            self._pipeline.set_scissor((previous.x, previous.y, previous.width, previous.height))

    # -- the frame --------------------------------------------------------
    def begin(self, viewport: tuple[int, int]) -> bool:
        """Make the overlay program current and set the screen-space state.

        Takes depth testing and face culling off and blending on, and does
        **not** remember what they were; :meth:`end` says what they are left
        as.  Public so a game can draw its own HUD into the same batch rather
        than standing up a second program for a handful of quads.  Every call
        must be matched by :meth:`end`.
        """
        width, height = int(viewport[0]), int(viewport[1])
        if not width or not height or not self.initialize():
            return False
        self._viewport = (width, height)
        programs.use_program(self._program)
        self._bind_texture = render_backend.current_gl().bind_texture
        self._block.set('viewport', (width, height))
        self._block.commit()
        self._pipeline = pipeline = render_state.cache()
        pipeline.set_depth(None)
        pipeline.set_cull(CullMode.NONE)
        pipeline.set_blend(BLEND_ALPHA)
        self._texture = None
        self._mode = self.BLEND
        self._scissor = None
        return True

    def end(self) -> None:
        """Draw what is left and leave the GL state in a documented condition.

        **This restores nothing.**  It sets a known state rather than the one
        it found, because reading the old one back means a ``glGet`` per
        setting on a path that runs every frame, and that is a pipeline stall
        on more drivers than it is worth.

        What a caller can rely on afterwards:

        * depth testing **on**, face culling **off**;
        * blending **off**;
        * the scissor test **off**;
        * no program bound, no vertex array bound, no buffer bound, and
          texture unit 0 unbound.

        So call it last in a frame, or set the state you need after it.  The
        overlay is drawn after everything else for exactly this reason.
        """
        try:
            self.flush()
        finally:
            self._pipeline.set_scissor(None)
            self._vao.unbind()
            self._vbo.unbind()
            self._bind_texture(TextureKind.TEXTURE_2D, 0, None)
            self._pipeline.set_blend(None)
            self._pipeline.set_depth(DepthState())
            programs.use_program(0)

    def drawTrees(self, trees: Sequence[Any], viewport: tuple[int, int],
                  now: Optional[float] = None) -> None:
        """Draw a run of widget trees, first to last, in one batch.

        ``now`` is the session's clock for this frame, which what moves over
        time -- a ripple across a control -- is drawn at; read where None.

        A tree is anything with a skin and a ``paintTree`` -- a HUD layer or an
        overlay panel -- and the order is the order they are drawn in, so
        whatever is last is on top.  One ``begin``/``end`` around all of them
        is what keeps a whole HUD plus the screen over it down to a handful of
        draw calls.
        """
        # Pictures decoded since the last frame become textures here, on the
        # render thread and before anything asks to draw one.
        self._pictures.pump()
        if now is None:
            from OpenGLContext.events import systemtime
            now = systemtime.systemTime()
        self.now = now
        if not self.begin(viewport):
            return
        width, height = self._viewport
        try:
            for tree in trees:
                self.skin = tree.activeSkin()
                if getattr(tree, 'scrim', False):
                    self.rect(Rect(0, 0, width, height), self.skin.scrimFill)
                tree.paintTree(self)
        finally:
            self.end()

    def draw(self, stack: Any, viewport: tuple[int, int]) -> None:
        """Draw every panel in a stack, oldest first so the newest is on top."""
        self.drawTrees(stack.panels, viewport)
