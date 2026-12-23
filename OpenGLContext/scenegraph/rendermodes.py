"""X_ITE's BlendMode and DepthMode: an appearance's own blending and depth state

An `Appearance`'s `blendMode` names the blend factors and equations its
fragments are combined with the frame by, and makes its shapes blended: they
are drawn with the transparent shapes, back to front. Its `depthMode` names
the depth test, the comparison, whether depth is written, the depth range
and a polygon offset, in whichever pass the shape is drawn. A shape with
either is drawn by itself rather than in an instanced group.

:func:`blend_state` and :func:`depth_state` read the nodes into the GL
values, with no GL: a name OpenGL does not have reads as the field's
default, as X_ITE reads it. :func:`applied` sets them around a draw and puts
back what the pass had.
"""
from __future__ import annotations

from OpenGLContext.render import immediate
from OpenGLContext.render import state as render_state
import contextlib
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple, Optional

from OpenGLContext.render.device import BlendFactor, BlendOperation, CompareFunction
from OpenGLContext.render.device import BlendState as PipelineBlend
from OpenGLContext.render.device import DepthState as PipelineDepth
from vrml.x3d import xite

#: The blend factors by their X_ITE names (OpenGL's, without `GL_`).
FACTORS = {
    'ZERO': BlendFactor.ZERO, 'ONE': BlendFactor.ONE, 'SRC_COLOR': BlendFactor.SRC_COLOR,
    'ONE_MINUS_SRC_COLOR': BlendFactor.ONE_MINUS_SRC_COLOR, 'DST_COLOR': BlendFactor.DST_COLOR,
    'ONE_MINUS_DST_COLOR': BlendFactor.ONE_MINUS_DST_COLOR, 'SRC_ALPHA': BlendFactor.SRC_ALPHA,
    'ONE_MINUS_SRC_ALPHA': BlendFactor.ONE_MINUS_SRC_ALPHA, 'DST_ALPHA': BlendFactor.DST_ALPHA,
    'ONE_MINUS_DST_ALPHA': BlendFactor.ONE_MINUS_DST_ALPHA, 'SRC_ALPHA_SATURATE': BlendFactor.SRC_ALPHA_SATURATE,
    'CONSTANT_COLOR': BlendFactor.CONSTANT_COLOR, 'ONE_MINUS_CONSTANT_COLOR': BlendFactor.ONE_MINUS_CONSTANT_COLOR,
    'CONSTANT_ALPHA': BlendFactor.CONSTANT_ALPHA, 'ONE_MINUS_CONSTANT_ALPHA': BlendFactor.ONE_MINUS_CONSTANT_ALPHA,
}
#: The blend equations by their X_ITE names.
EQUATIONS = {
    'FUNC_ADD': BlendOperation.ADD, 'FUNC_SUBTRACT': BlendOperation.SUBTRACT,
    'FUNC_REVERSE_SUBTRACT': BlendOperation.REVERSE_SUBTRACT, 'MIN': BlendOperation.MIN, 'MAX': BlendOperation.MAX,
}
#: The depth comparisons by DepthMode's names.
COMPARISONS = {
    'NEVER': CompareFunction.NEVER, 'LESS': CompareFunction.LESS, 'EQUAL': CompareFunction.EQUAL,
    'LESS_EQUAL': CompareFunction.LESS_EQUAL, 'GREATER': CompareFunction.GREATER,
    'NOT_EQUAL': CompareFunction.NOT_EQUAL, 'GREATER_EQUAL': CompareFunction.GREATER_EQUAL,
    'ALWAYS': CompareFunction.ALWAYS,
}


class BlendMode(xite.BlendMode):
    """X_ITE's BlendMode: the blend function an appearance draws with"""


class DepthMode(xite.DepthMode):
    """X_ITE's DepthMode: the depth state an appearance draws with"""


class BlendState(NamedTuple):
    """The four blend factors, the two blend equations, and the blend colour"""

    source_color: BlendFactor
    destination_color: BlendFactor
    source_alpha: BlendFactor
    destination_alpha: BlendFactor
    color_equation: BlendOperation
    alpha_equation: BlendOperation
    color: "tuple[float, float, float, float]"


class DepthState(NamedTuple):
    """Whether the depth test runs, its comparison, whether depth is written,
    the depth range and the polygon offset's (factor, units)"""

    test: bool
    comparison: CompareFunction
    write: bool
    near_far: "tuple[float, float]"
    offset: "tuple[float, float]"


def _named(table: "dict[str, Any]", value: Any, default: str) -> Any:
    return table.get(str(value), table[default])


def blend_state(mode: Any) -> BlendState:
    """The blend state a BlendMode node names"""
    color = tuple(float(value) for value in tuple(mode.blendColor)[:4])
    return BlendState(
        _named(FACTORS, mode.sourceColorFactor, 'SRC_ALPHA'),
        _named(FACTORS, mode.destinationColorFactor, 'ONE_MINUS_SRC_ALPHA'),
        _named(FACTORS, mode.sourceAlphaFactor, 'ONE'),
        _named(FACTORS, mode.destinationAlphaFactor, 'ONE_MINUS_SRC_ALPHA'),
        _named(EQUATIONS, mode.colorEquation, 'FUNC_ADD'),
        _named(EQUATIONS, mode.alphaEquation, 'FUNC_ADD'),
        (color[0], color[1], color[2], color[3]),
    )


def depth_state(mode: Any) -> DepthState:
    """The depth state a DepthMode node names"""
    near, far = (float(value) for value in tuple(mode.depthRange)[:2])
    factor, units = (float(value) for value in tuple(mode.polygonOffset)[:2])
    return DepthState(bool(mode.depthTest), _named(COMPARISONS, mode.depthFunction, 'LESS_EQUAL'),
                      bool(mode.depthMask), (near, far), (factor, units))


def modes_of(appearance: Any) -> "tuple[Any, Any]":
    """The (BlendMode, DepthMode) nodes `appearance` has, each None where it has none"""
    blend = getattr(appearance, 'blendMode', None) or None
    depth = getattr(appearance, 'depthMode', None) or None
    return blend, depth


def has_modes(appearance: Any) -> bool:
    """Whether `appearance` names a BlendMode or a DepthMode"""
    # Read directly: every shape asks it in every frame, and a mode node is true where it exists.
    return bool(getattr(appearance, 'blendMode', None)) or bool(getattr(appearance, 'depthMode', None))


def mode_memo() -> "Callable[[Any], bool]":
    """A :func:`has_modes` that is asked once for each appearance it is given

    For a walk over many shapes that share a few appearances; the answers last as long as the callable.
    """
    known: dict[Any, bool] = {}

    def moded(appearance: Any) -> bool:
        found = known.get(appearance)
        if found is None:
            found = known[appearance] = has_modes(appearance)
        return found

    return moded


def pipeline_blend(mode: Any) -> PipelineBlend:
    """The blending a pipeline draws with for a BlendMode node"""
    found = blend_state(mode)
    return PipelineBlend(
        found.source_color, found.destination_color, found.color_equation,
        found.source_alpha, found.destination_alpha, found.alpha_equation, constant=found.color)


def pipeline_depth(mode: Any) -> PipelineDepth:
    """The depth state a pipeline draws with for a DepthMode node

    A switched-off depth test writes no depth and takes no polygon offset.  The depth range is
    not part of it (:func:`depth_state` reads it).
    """
    state = depth_state(mode)
    if not state.test:
        return PipelineDepth(False, CompareFunction.ALWAYS)
    factor, units = state.offset
    return PipelineDepth(state.write, state.comparison, units, factor)


def device_modes(appearance: Any) -> "Optional[tuple[Optional[PipelineBlend], Optional[PipelineDepth]]]":
    """The (blending, depth state) `appearance`'s modes draw a pipeline with, None where it has neither"""
    blend, depth = modes_of(appearance)
    if blend is None and depth is None:
        return None
    return (None if blend is None else pipeline_blend(blend), None if depth is None else pipeline_depth(depth))


@contextlib.contextmanager
def applied(appearance: Any) -> Iterator[None]:
    """`appearance`'s blend and depth state for the block, the pass's after it

    The pipeline state in force is put back after a BlendMode or a DepthMode, as the cache
    keeps it; the depth range returns to (0, 1) and the blend colour to what it was.
    """
    blend, depth = modes_of(appearance)
    if blend is None and depth is None:
        yield
        return
    pipeline = render_state.cache()
    wanted = pipeline.snapshot()
    near_far = None
    if depth is not None:
        state = depth_state(depth)
        near_far = state.near_far
        # The polygon offset is the state's (factor, units); a switched-off depth test takes the offset with it.
        wanted = wanted.but(depth=PipelineDepth(
            state.write, state.comparison, state.offset[1], state.offset[0]) if state.test else None)
    colour = None
    if blend is not None:
        found = blend_state(blend)
        colour = pipeline.blend_color()
        pipeline.set_blend_color(*found.color)
        wanted = wanted.but(blend=PipelineBlend(
            found.source_color, found.destination_color, found.color_equation,
            found.source_alpha, found.destination_alpha, found.alpha_equation))
    try:
        if near_far is not None:
            immediate.depth_range(*near_far)
        with pipeline.scoped(wanted):
            yield
    finally:
        if near_far is not None:
            immediate.depth_range(0.0, 1.0)
        if colour is not None:
            pipeline.set_blend_color(*colour)
