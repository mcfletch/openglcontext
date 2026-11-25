"""The grid a view is measured against.

An editor's views draw a grid to place things on: one line every so many
units, a heavier one every tenth, in the plane the view looks at. A plan view
and one that turns are ruled across the ground; an elevation is ruled in its
own upright plane, which is where its measurements are.

How closely it is ruled follows the view's scale. A grid at a fixed spacing is
a sheet of solid lines when the view is zoomed out and a bare field when it is
zoomed in, so the step is chosen from the ones a ruler is marked in -- one, two
and five in every decade -- as the one that lands nearest a comfortable number
of pixels apart.

:class:`Grid` is a node the application puts in its scene, once, and a view is
ruled where its :class:`~OpenGLContext.multiview.views.ViewStyle` says
``grid=True``::

    scene.children.append(Grid())
    front = View(OrthoViewPlatform(OrthoView('front')), name='front',
                 style=ViewStyle(background=(0.32, 0.33, 0.35), grid=True))

What a view is ruled with is :func:`lines_for`, which is arithmetic and holds no
GL, so it can be asked and tested without a window.
"""
from __future__ import annotations

import math
from typing import Any, NamedTuple, Optional

import numpy as np
from vrml import field, node
from vrml.vrml97 import nodetypes

from OpenGLContext.multiview.views import View
from OpenGLContext.passes.shapestate import PLAIN_SORT_KEY
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import draws, resources
from OpenGLContext.render.compat import Feature, MatrixStack, Primitive, StateGroup
from OpenGLContext.render.device import PrimitiveTopology, TextureKind

__all__ = ['Grid', 'GridLines', 'lines_for', 'spacing_for',
           'DECADE', 'WANTED_PIXELS', 'HEAVY_EVERY', 'MAXIMUM_LINES']

#: The base the steps are chosen in: one, two and five of every power of ten.
DECADE = 10.0

#: How far apart the lines are aimed to be, in pixels. The step chosen is the
#: one of a ruler's that lands nearest this.
WANTED_PIXELS = 24.0

#: Every so many lines is drawn heavier, so the eye can count along the grid
#: rather than measuring it.
HEAVY_EVERY = 10

#: The steps a ruler is marked in, within one decade.
STEPS = (1.0, 2.0, 5.0)

#: The most lines drawn on each side of a view's middle, in each direction. A
#: pinned spacing finer than that for the view is ruled a decade coarser, as
#: often as it takes, so the lines still fall on multiples of it.
MAXIMUM_LINES = 200

Point = tuple[float, float, float]


class GridLines(NamedTuple):
    """What a view's grid is drawn from.

    ``segments`` are the lines as world-space pairs, ``heavy`` the indices of
    those drawn heavier, and ``spacing`` how many units apart they are.
    """

    segments: list[tuple[Point, Point]]
    heavy: list[int]
    spacing: float


def spacing_for(shown: float, pixels: int) -> float:
    """How many units apart to rule a view showing ``shown`` units in ``pixels``.

    One of :data:`STEPS` in some decade: the one that puts the lines nearest
    :data:`WANTED_PIXELS` apart, so a grid stays readable at any zoom.
    """
    shown = abs(float(shown))
    pixels = abs(int(pixels))
    if shown <= 0.0 or pixels <= 0:
        return 1.0
    wanted = shown * WANTED_PIXELS / pixels
    power = math.floor(math.log10(wanted)) if wanted > 0 else 0
    best, nearest = STEPS[0] * DECADE ** power, None
    for reach in (power, power + 1):
        for step in STEPS:
            candidate = step * DECADE ** reach
            apart = abs(math.log10(candidate / wanted))
            if nearest is None or apart < nearest:
                best, nearest = candidate, apart
    return best


def _pinned_step(spacing: Optional[float], reach: float) -> Optional[float]:
    """The step a pinned ``spacing`` rules a view reaching ``reach`` at.

    None where no spacing is pinned, or where it is no distance at all (zero,
    negative, infinite or not a number), so the view is ruled to its own scale.
    A spacing finer than :data:`MAXIMUM_LINES` allows is coarsened by decades.
    """
    if spacing is None or not math.isfinite(spacing) or spacing <= 0.0:
        return None
    step = float(spacing)
    wanted = reach / MAXIMUM_LINES
    if step < wanted:
        step *= DECADE ** math.ceil(math.log10(wanted / step))
    return step


def _plane(view: View) -> Optional[tuple[np.ndarray, np.ndarray, Point, float]]:
    """The two world directions a view is ruled along, its middle, and its scale.

    An elevation is ruled in its own plane; a plan view and one that turns are
    ruled across the ground, which is the plane things stand on.
    """
    camera = getattr(view.camera, 'view', None)
    if camera is None:
        return None
    across = np.array([1.0, 0.0, 0.0])
    along = np.array([0.0, 0.0, 1.0])
    if hasattr(camera, 'orbit'):                    # a camera that turns
        target = camera.target()
        middle = (float(target[0]), 0.0, float(target[2]))
        shown = 2.0 * camera.distance * math.tan(math.radians(camera.fov) / 2.0)
        return across, along, middle, shown
    centre = tuple(float(value) for value in camera.centre)
    direction = getattr(camera, 'direction', None)
    if direction is None:                           # a plan view of an editor
        return across, along, (centre[0], 0.0, centre[1]), float(camera.span)
    if direction in ('top', 'bottom'):
        middle = (centre[0], 0.0, centre[2])
        return across, along, middle, float(camera.span)
    # An elevation: ruled in the plane it looks at, which is its own axes.
    return (np.asarray(camera.right, 'd'), np.asarray(camera.up, 'd'),
            (centre[0], centre[1], centre[2]), float(camera.span))


def lines_for(view: View, spacing: Optional[float] = None) -> Optional[GridLines]:
    """The lines to rule ``view`` with, or None for a view with no camera.

    The lines stand on the step rather than where the view happens to be, so
    one falls on every round number and the grid reads as a ruler.
    """
    found = _plane(view)
    if found is None:
        return None
    across, along, middle, shown = found
    width, height = view.size
    height = int(height) or 1
    width = int(width) or height
    # As much as the view shows, and half again, so a view panned between
    # frames is still ruled to its edges.
    reach = max(shown, shown * width / height) * 0.75
    step = _pinned_step(spacing, reach) or spacing_for(shown, height)
    count = int(math.ceil(reach / step))
    origin = np.asarray(middle, 'd')
    # Where the middle of the view falls on the grid, so the lines are on the
    # step and not on the camera.
    offset_x = round(float(np.dot(origin, across)) / step) * step
    offset_y = round(float(np.dot(origin, along)) / step) * step
    segments: list[tuple[Point, Point]] = []
    heavy: list[int] = []
    for direction, other, offset, other_offset in (
            (across, along, offset_x, offset_y),
            (along, across, offset_y, offset_x)):
        for index in range(-count, count + 1):
            at = offset + index * step
            reach_to = other_offset + reach
            reach_from = other_offset - reach
            start = direction * at + other * reach_from
            end = direction * at + other * reach_to
            if round(at / step) % HEAVY_EVERY == 0:
                heavy.append(len(segments))
            segments.append((
                (float(start[0]), float(start[1]), float(start[2])),
                (float(end[0]), float(end[1]), float(end[2]))))
    return GridLines(segments, heavy, step)


class Grid(nodetypes.Rendering, nodetypes.Children, node.Node):
    """A ruled grid, drawn in each view whose style asks for one.

    The lines are in world coordinates, ruled to each view as it is drawn, so
    where the node sits in the scene moves nothing; put it at the top of the
    scene. ``spacing`` pins how many units apart the lines are, and 0 rules
    each view to its own scale. ``colour`` and ``heavyColour`` are what the
    ordinary and the every-tenth lines are drawn in.

    It takes no picks, casts no shadow, and adds nothing to the scene's bounds.
    """

    PROTO = 'Grid'
    #: How many units apart the lines are; 0 for each view's own scale.
    spacing = field.newField('spacing', 'SFFloat', 1, 0.0)
    #: What the ordinary lines are drawn in.
    colour = field.newField('colour', 'SFColor', 1, (0.35, 0.36, 0.38))
    #: What every tenth line is drawn in.
    heavyColour = field.newField('heavyColour', 'SFColor', 1, (0.5, 0.51, 0.54))

    pickable = False
    castShadow = False

    def linesFor(self, view: Optional[View]) -> Optional[GridLines]:
        """What to rule ``view`` with, or None where its style asks for no grid."""
        if view is None or not getattr(view.style, 'grid', False):
            return None
        return lines_for(view, float(self.spacing) or None)

    def vertices(self, lines: GridLines) -> np.ndarray:
        """``lines`` as ``(x, y, z, r, g, b)`` rows, two to a segment, for ``GL_LINES``."""
        rows = np.empty((len(lines.segments) * 2, 6), dtype=np.float32)
        if not len(rows):
            return rows
        rows[:, :3] = np.asarray(lines.segments, dtype=np.float32).reshape(-1, 3)
        rows[:, 3:] = np.asarray(self.colour, dtype=np.float32)[:3]
        heavy = np.asarray(lines.heavy, dtype=np.intp)
        if len(heavy):
            colour = np.asarray(self.heavyColour, dtype=np.float32)[:3]
            rows[heavy * 2, 3:] = colour
            rows[heavy * 2 + 1, 3:] = colour
        return rows

    # -- the node protocol the render pass reads ----------------------------
    #: The key it sorts under, which does not change (:func:`~OpenGLContext.passes.shapestate.neutral`).
    fixedSortKey: tuple[Any, ...] = PLAIN_SORT_KEY

    def sortKey(self, mode: Any, matrix: Any) -> tuple[Any, ...]:
        """Opaque, keyed as a shape with no appearance is."""
        return self.fixedSortKey

    def boundingVolume(self, mode: Any) -> Any:
        """A volume with no extent: ruled to each view, so kept by every frustum.

        The base volume has no corners, which is what the frame's frustum test
        keeps and what a union of the scene's bounds passes over. The one volume
        is answered each time, so the walk of the scene keeps the grid's entry.
        """
        from OpenGLContext.scenegraph import boundingvolume  # noqa: PLC0415 the scenegraph imports this module
        current = boundingvolume.getCachedVolume(self)
        if current is not None:
            return current
        return boundingvolume.cacheVolume(self, boundingvolume.BoundingVolume(), [(self, None)])

    def Render(self, mode: Any = None) -> int:
        """Rule the view being drawn, if its style asks for a grid."""
        if (mode is None or getattr(mode, 'shadow_pass', False)
                or not getattr(mode, 'visible', True)):
            return 1
        lines = self.linesFor(getattr(mode, 'view', None))
        if lines is None or not lines.segments:
            return 1
        rows = self.vertices(lines)
        if getattr(mode, 'shader_mode', False):
            self._drawShader(mode, rows)
        else:
            self._drawLegacy(mode, rows)
        return 1

    def _drawShader(self, mode: Any, rows: np.ndarray) -> None:
        """The lines through the pass's per-vertex-colour line program."""
        from OpenGLContext.render.device import BufferHint, BufferUsage, VertexFormat
        from OpenGLContext.scenegraph.vertexsemantics import LOC_COLOR, LOC_POSITION
        shader = getattr(mode, 'shader_program', None)
        if shader is None or not shader.use_line():
            return
        try:
            shader.set_matrices(mode.getModelView(), mode.projection,
                                program=shader.line_program)
            buffers = mode.cache.getData(self, key='grid_gpu')
            if buffers is None:
                vao = resources.create_vertex_array()
                vbo = resources.create_buffer(BufferUsage.VERTEX, hint=BufferHint.STREAM)
                stride = rows.strides[0]
                vao.attribute(LOC_POSITION, vbo, VertexFormat.FLOAT32X3, stride, 0)
                vao.attribute(LOC_COLOR, vbo, VertexFormat.FLOAT32X3, stride, 12)
                vao.unbind()
                buffers = (vao, vbo)
                mode.cache.holder(self, buffers, key='grid_gpu')
            vao, vbo = buffers
            vbo.replace(rows)
            vao.bind()
            try:
                draws.draw_arrays(PrimitiveTopology.LINE_LIST, len(rows))
            finally:
                vao.unbind()
                vbo.unbind()
        finally:
            shader.use(lit=True)

    def _drawLegacy(self, mode: Any, rows: np.ndarray) -> None:
        """The lines with the fixed-function pipeline, in the camera's frame."""
        compat = render_compat.of_mode(mode)
        compat.push_attributes(StateGroup.ENABLE | StateGroup.CURRENT)
        compat.matrix_mode(MatrixStack.MODELVIEW)
        compat.push_matrix()
        try:
            compat.load_matrix(np.asarray(mode.getModelView(), dtype=np.float32))
            compat.disable(Feature.LIGHTING)
            resources.set_fixed_function_texturing(TextureKind.TEXTURE_2D, False)
            compat.draw_immediate(Primitive.LINES, rows[:, :3], colors=rows[:, 3:6])
        finally:
            compat.pop_matrix()
            compat.pop_attributes()
