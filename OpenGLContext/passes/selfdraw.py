"""What the lit pass draws for a shape whose geometry draws itself, resolved once and replayed while nothing it was made
from changes

A point set, a line set and a text are not meshes: each draws through a program of its own, or through the lit program
with a buffer it keeps. Which program, which uniforms, which buffer, which vertex array and which ranges are resolved
once, and an :class:`OwnDraw` holds the answers for one shape. The geometry makes it (``ownDraw(shape, mode)``) and the
shape's :class:`~OpenGLContext.passes.shapedraw.ShapeDraw` keeps it beside the shape's other state, so it is made again
when a field of a node the shape reaches is set.

A draw from it is a comparison with what the program holds from the draw before and a call for each
difference: the program switch, the uniforms of its :class:`OwnState` (one object stands for each
distinct set of values, compared with ``is``), the vertex array, the matrices and the draw. A *phase*
is state a kind of draw needs for as long as such draws follow one another, such as point sizes set by
the vertex shader, and is entered once for the run and left when something else is drawn.
"""
from __future__ import annotations

import functools
from collections.abc import Callable, Hashable, Sequence
from typing import Any, Optional

from OpenGLContext.passes.drawingsize import output_viewport, pixel_scale
from OpenGLContext.render import immediate, resources
from OpenGLContext.render import state as render_state
from OpenGLContext.render.state import BLEND_ALPHA

__all__ = ['ArrayDraw', 'COVERAGE', 'NO_STATE', 'OBJECT_ID_ATTACHMENT', 'OwnDraw', 'OwnState', 'POINTS', 'WideLineDraw',
           'own_state']

#: The draw buffer a pass writes the packed object id to, which a blended point must not be mixed into.
OBJECT_ID_ATTACHMENT = 1

#: A uniform a draw sets: its name, its value and the kind of setter that uploads it (``'float'``, ``'int'``,
#: ``'vec3'``, ``'vec4'``).
Uniform = tuple[str, Any, str]


class OwnState:
    """The uniforms an own draw leaves set on its program

    One is made for each distinct set of values, so two draws that leave a program alike hold the
    same object and a pass compares them with ``is``.
    """

    __slots__ = ('uniforms',)

    def __init__(self, uniforms: tuple[Uniform, ...]) -> None:
        self.uniforms = uniforms


#: The states made, by what they set. A state not found here is made again, so a table that is
#: emptied costs one application of the uniforms and is never wrong.
_STATES: dict[Hashable, OwnState] = {}
_MOST_STATES = 4096

#: The state of a draw that sets no uniform.
NO_STATE = OwnState(())


def own_state(uniforms: Sequence[Uniform]) -> OwnState:
    """The :class:`OwnState` setting ``uniforms``, one object for the same values"""
    key = tuple(uniforms)
    if not key:
        return NO_STATE
    found = _STATES.get(key)
    if found is None:
        if len(_STATES) >= _MOST_STATES:
            _STATES.clear()
        found = _STATES[key] = OwnState(key)
    return found


class Phase:
    """State a kind of draw sets for the run of draws of its kind that follow one another"""

    @staticmethod
    def enter(shader: Any, mode: Any) -> Callable[[], None]:
        """Set the state; the function that puts it back"""
        raise NotImplementedError


class _Points(Phase):
    """Points sized by the vertex shader, blended unless the pass is drawing the blended shapes

    The blend leaves the packed object id alone: blending it uses the id's own alpha byte as the
    factor, which is 0 for most ids, so the id would be multiplied to zero and the point could not be picked.
    """

    @staticmethod
    def enter(shader: Any, mode: Any) -> Callable[[], None]:
        blended = bool(getattr(mode, 'transparent', False))
        immediate.set_program_point_size(True)
        pipeline = render_state.cache()
        if not blended:
            pipeline.set_blend(BLEND_ALPHA)
            immediate.disable_attachment_blend(OBJECT_ID_ATTACHMENT)
        return functools.partial(_Points.leave, pipeline, blended)

    @staticmethod
    def leave(pipeline: Any, blended: bool) -> None:
        if not blended:
            pipeline.set_blend(None)
        immediate.set_program_point_size(False)


#: The phase of the draws of points.
POINTS = _Points


class _Coverage(Phase):
    """Draws through a page of text coverage, which the next draw of a material and its maps sets up again"""

    @staticmethod
    def enter(shader: Any, mode: Any) -> Callable[[], None]:
        release: Callable[[], None] = shader.release_coverage
        return release


#: The phase of the draws of text.
COVERAGE = _Coverage


class OwnDraw:
    """What a geometry that draws itself keeps to draw itself again

    ``attribute`` names the program the draw is made with, as the lit program's shader holds it
    (``'point_program'``, ``'line_program'``, ``'unlit_program'``, ``'wide_line_program'`` or
    ``'program'``). ``phase`` is the state the draw needs for as long as draws of its kind follow
    one another, or None.
    """

    __slots__ = ()

    attribute = 'program'
    phase: Optional[type[Phase]] = None

    def state_for(self, mode: Any) -> OwnState:
        """The uniforms the draw leaves set on its program, in the frame ``mode`` is drawing"""
        return NO_STATE

    def draw(self, shader: Any, program: int, mode: Any, front: Any, row: int) -> None:
        """Bind what differs from the draw before and draw; the program is bound and holds the state's uniforms and the
        matrices of the draw

        ``front`` is the winding that is front for triangles wound counter-clockwise under the draw's placement,
        and ``row`` the draw's row of the run's :class:`~OpenGLContext.passes.drawrecords.DrawRecords`.
        """
        raise NotImplementedError


class ArrayDraw(OwnDraw):
    """Vertex arrays drawn from one vertex array object: a set of points, or the ranges of a set of polylines

    ``draw_call`` issues the draw with ``vao`` bound. A constant ``colour`` is the value of the
    colour input where the vertex array has no colour array.
    """

    __slots__ = ('attribute', 'colour', 'draw_call', 'phase', 'state', 'vao')

    def __init__(self, attribute: str, state: OwnState, vao: Any, draw_call: Callable[[], None],
                 phase: Optional[type[Phase]] = None, colour: Optional[Sequence[float]] = None) -> None:
        self.attribute = attribute
        self.state = state
        self.vao = vao
        self.draw_call = draw_call
        self.phase = phase
        self.colour = colour

    def state_for(self, mode: Any) -> OwnState:
        return self.state

    def draw(self, shader: Any, program: int, mode: Any, front: Any, row: int) -> None:
        if self.colour is not None:
            from OpenGLContext.scenegraph.vertexsemantics import LOC_COLOR  # noqa: PLC0415 the scenegraph imports the passes
            resources.set_constant_attribute(LOC_COLOR, self.colour)
        shader.bind_own_vertex_array(self.vao)
        self.draw_call()


class PointDraw(ArrayDraw):
    """Points drawn from one vertex array object, in a size authored in the window's pixels

    ``size`` is a :class:`~OpenGLContext.scenegraph.drawproperties.PointSize` and ``uniforms`` the
    rest of the draw's state. The size the program is given is the authored one times
    :func:`~OpenGLContext.passes.drawingsize.pixel_scale`, so a point covers the same part of the
    picture when the scene is drawn at a fraction of the window.
    """

    __slots__ = ('_rest', '_size', '_sized')

    def __init__(self, attribute: str, size: Any, uniforms: Sequence[Uniform], vao: Any,
                 draw_call: Callable[[], None]) -> None:
        super().__init__(attribute, NO_STATE, vao, draw_call, POINTS)
        self._size = size
        self._rest = tuple(uniforms)
        self._sized: Optional[tuple[float, OwnState]] = None

    def state_for(self, mode: Any) -> OwnState:
        scale = pixel_scale(mode)
        held = self._sized
        if held is not None and held[0] == scale:
            return held[1]
        size = self._size.scaled(scale)
        found = own_state([
            ('pointSizeScale', float(size.scale), 'float'),
            ('pointSizeMinimum', float(size.minimum), 'float'),
            ('pointSizeMaximum', float(size.maximum), 'float'),
            ('pointSizeAttenuation', tuple(float(each) for each in size.attenuation), 'vec3'),
            *self._rest,
        ])
        self._sized = (scale, found)
        return found


class WideLineDraw(ArrayDraw):
    """Polylines drawn as quads facing the screen: the program's uniforms hold the line's style and the viewport's size

    ``style`` is a :class:`~OpenGLContext.scenegraph.drawproperties.LineStyle`.
    """

    __slots__ = ('_viewport', 'style')

    def __init__(self, state: OwnState, style: Any, vao: Any, draw_call: Callable[[], None],
                 colour: Optional[Sequence[float]] = None) -> None:
        super().__init__('wide_line_program', state, vao, draw_call, None, colour)
        self.style = style
        self._viewport: Optional[tuple[tuple[int, int], OwnState]] = None

    def state_for(self, mode: Any) -> OwnState:
        viewport = output_viewport(mode)
        size = (int(viewport[2]), int(viewport[3]))
        held = self._viewport
        if held is not None and held[0] == size:
            return held[1]
        style = self.style
        dashes = list(style.pattern[:_MAX_DASHES])
        if len(dashes) % 2:
            dashes = dashes[:-1]
        uniforms: list[Uniform] = [
            ('lineWidth', float(style.width), 'float'),
            ('viewportSize', (float(size[0]), float(size[1])), 'vec2'),
            ('dashCount', len(dashes), 'int'),
            ('dashPeriod', float(sum(dashes)), 'float'),
        ]
        if dashes:
            uniforms.append(('dashes', tuple(float(each) for each in dashes + [0.0] * (_MAX_DASHES - len(dashes))),
                             'float'))
        found = own_state(uniforms)
        self._viewport = (size, found)
        return found


#: The longest dash pattern the wide-line program takes (``shaderpass.MAX_DASHES``).
_MAX_DASHES = 8
