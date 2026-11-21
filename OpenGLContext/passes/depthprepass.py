"""A depth pre-pass: the frame's opaque surfaces go into the depth buffer before they are lit.

A scene built from large merged meshes (a tile of a town is one mesh per
material) cannot be drawn nearest-first, so the lit program runs on every
fragment of every surface that is later covered, and at a high resolution that
is most of the frame. The pre-pass draws the surfaces that write every fragment
they cover with the position-only depth program, which costs a vertex transform
and a depth write per triangle. The depth is written a polygon offset behind the
surface, and the lit pass draws with the depth function it always has: a surface
is nearer than its own offset depth and so is lit, a surface behind another is
farther than the nearer one's offset depth and is rejected before the lit
fragment shader runs. Two surfaces at one depth are won by the one drawn first, as
they are without a pre-pass.

Only a surface that writes all of what it covers can go in: an alpha-tested or
blended material, a shape that brings a program of its own or sets its own depth
state, a skinned or waving mesh and an octahedral impostor each leave the pre-pass
and are drawn by the lit pass alone. They still test against the depth the
pre-pass wrote, and a masked card that is nearer still writes its own.

A geometry goes in only if it says its depth draw is the surface its lit draw
makes (``depthMatchesDraw``): a distance-chosen level of detail draws a level the
depth draw does not.

The depth program and the lit program's vertex stage both declare
``invariant gl_Position`` and compute it from the same expression, so a surface
written by one is at the depth the other computes for it.

``ContextDefinition.depthPrepass`` (env: ``OPENGLCONTEXT_DEPTH_PREPASS``) switches
it; docs/renderpasses.rst describes when it is used.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Optional

from OpenGL.GL import GL_POLYGON_OFFSET_FILL, glColorMask, glPolygonOffset
from vrml import cache, protofunctions

from OpenGLContext import renderoptions
from OpenGLContext.passes import glstate
from OpenGLContext.scenegraph import rendermodes
from OpenGLContext.scenegraph.physicalmaterial import (
    appearance_alpha, pbr_material, two_sided,
)

if TYPE_CHECKING:
    from OpenGLContext.passes.renderstats import RenderStats
    from OpenGLContext.passes.shaderpass import VRML97ShaderProgram

__all__ = [
    'DepthPrepassMixin', 'PREPASS_MINIMUM', 'depth_geometry', 'writes_whole_surface',
]

#: Fewer shapes than this leave too little hidden surface for a second pass over
#: them to pay for the draws it makes.
PREPASS_MINIMUM = 32

#: The polygon offset the depth is written behind its surface by, as ``glPolygonOffset`` takes it. The lit
#: draw of a surface computes the depth the depth draw did (both vertex stages declare ``invariant
#: gl_Position`` from one expression), so any offset past zero puts it nearer than what the pre-pass wrote.
OFFSET_FACTOR = 1.0
OFFSET_UNITS = 2.0

_KEY = 'depth-prepass'

#: Geometry classes that can be drawn into a depth map, by class.
_DEPTH_DRAWN: "dict[type, bool]" = {}


def writes_whole_surface(appearance: Any) -> bool:
    """Whether a surface drawn with ``appearance`` writes every fragment it covers

    False for an alpha-tested or blended material, a transmissive one, an
    octahedral impostor, a back face with a material of its own, and an
    appearance that brings a program or names a blend or depth mode. Kept in
    vrml's cache against the appearance until a field it was read from is set:
    the appearance's own fields and those of its materials and texture.
    """
    from vrml import node
    if not appearance:
        return True
    if not isinstance(appearance, node.Node):
        return _compute(appearance)
    holder = cache.CACHE.getHolder(appearance, _KEY)
    if holder is None or holder.data is None:
        holder = cache.CACHE.holder(appearance, [_compute(appearance)], _KEY)
        _depend(holder, appearance)
    whole: bool = holder.data[0]
    return whole


def _compute(appearance: Any) -> bool:
    if getattr(appearance, 'bringsProgram', False) or rendermodes.has_modes(appearance):
        return False
    if appearance_alpha(appearance)[0] != 'OPAQUE':
        return False
    if two_sided(appearance):
        return False
    material = pbr_material(appearance)
    return not (float(getattr(material, 'transparency', 0.0) or 0.0) > 0.0
                or float(getattr(material, 'transmission', 0.0) or 0.0) > 0.0
                or int(getattr(material, 'octahedralViews', 0) or 0) > 0)


def _depend(holder: Any, appearance: Any) -> None:
    """Make `holder` clear when a field the answer is read from is set"""
    sources = [appearance]
    for name in ('material', 'backMaterial', 'texture'):
        source = getattr(appearance, name, None)
        if source:
            sources.append(source)
            # A material's transmission and the like are fields of its extension nodes
            sources.extend(getattr(source, 'extensions', None) or ())
    for source in sources:
        for declared in protofunctions.getFields(source):
            if not declared.name.startswith(' '):
                holder.depend(source, declared)


def _can_draw_depth(kind: type) -> bool:
    found = _DEPTH_DRAWN.get(kind)
    if found is None:
        found = _DEPTH_DRAWN[kind] = (callable(getattr(kind, 'depthDraw', None))
                                      and bool(getattr(kind, 'depthMatchesDraw', False))
                                      and not getattr(kind, 'drawsOwnProgram', False))
    return found


def depth_geometry(shape: Any, shape_class: Any) -> Optional[Any]:
    """The geometry of ``shape`` if the pre-pass can draw it, else None

    ``shape_class`` is :class:`~OpenGLContext.scenegraph.shape.Shape`, passed
    in because the scenegraph imports the passes.
    """
    if not isinstance(shape, shape_class) or shape.shadowOnly or not shape.objectsReady:
        return None
    geometry = shape.geometry
    if not geometry or not _can_draw_depth(type(geometry)):
        return None
    if getattr(geometry, 'waveStyle', None) or getattr(geometry, 'skin_joints', None) is not None:
        return None
    if not writes_whole_surface(shape.drawnAppearance):
        return None
    return geometry


class DepthPrepassMixin:
    """The pass's side of the depth pre-pass: which shapes, drawn how, and when it is worth it"""

    if TYPE_CHECKING:
        shader_program: Optional[VRML97ShaderProgram]
        projection: Any
        matrix: Any
        stats: RenderStats
        clipPlanes: Any
        viewerEyes: Optional[list[Any]]
        viewCopies: int

        def frameShading(self) -> str: ...

        def renderFailed(self, where: str, node: Any, err: BaseException) -> None: ...
        def recoverFromFailedDraw(self, shader: Any) -> None: ...

    def depthPrepassEnabled(self) -> bool:
        """Whether the definition (or ``OPENGLCONTEXT_DEPTH_PREPASS``) allows a pre-pass"""
        return renderoptions.flag(
            self, 'depthPrepass', renderoptions.env_flag('OPENGLCONTEXT_DEPTH_PREPASS', False))

    def depthPrepassPossible(self) -> bool:
        """Whether the draw state this frame leaves the depth program able to stand in for the lit one

        A frame drawn through user clip planes or for several views at once is
        positioned by the lit program's own stage, which the depth program does
        not repeat. A frame of points or lines has no surfaces to hide behind.
        """
        from OpenGLContext.passes import shading
        shader = self.shader_program
        return bool(shader is not None and getattr(shader, 'depth_program', None)
                    and not self.clipPlanes and self.viewerEyes is None
                    and not self.viewCopies
                    and shading.polygon_mode(self.frameShading()) is None)

    def renderDepthPrepass(self, records: Sequence[Any]) -> int:
        """Write the depth of every opaque record the pre-pass can draw; the count drawn

        The depth goes in behind its surface by :data:`OFFSET_FACTOR` and
        :data:`OFFSET_UNITS`; the depth function is the frame's own. Where fewer
        than :data:`PREPASS_MINIMUM` shapes qualify, or the frame cannot take a
        pre-pass, it draws nothing.
        """
        if not self.depthPrepassEnabled() or not self.depthPrepassPossible():
            return 0
        from OpenGLContext.scenegraph.shape import Shape
        chosen = []
        for record in records:
            geometry = depth_geometry(record[5], Shape)
            if geometry is not None:
                chosen.append((record, geometry))
        if len(chosen) < PREPASS_MINIMUM:
            return 0
        shader = self.shader_program
        assert shader is not None, 'a pre-pass is made with the pass program'
        depth_program = shader.use_depth()
        glColorMask(False, False, False, False)
        begin = getattr(shader, 'beginDrawQueue', None)
        if begin is not None:
            begin()
        try:
            with glstate.enabled(GL_POLYGON_OFFSET_FILL):
                glPolygonOffset(OFFSET_FACTOR, OFFSET_UNITS)
                try:
                    for record, geometry in chosen:
                        self.matrix = record[1]
                        shader.set_matrices(record[1], self.projection, program=depth_program)
                        try:
                            geometry.depthDraw(self)
                        except Exception as err:
                            self.renderFailed('depth pre-pass', geometry, err)
                            self.recoverFromFailedDraw(shader)
                            shader.use_depth()
                finally:
                    # Made while the offset is still on: what the queue holds is the pre-pass's
                    end_queue = getattr(shader, 'endDrawQueue', None)
                    if end_queue is not None:
                        end_queue()
        finally:
            glColorMask(True, True, True, True)
        self.stats.prepass += len(chosen)
        return len(chosen)
