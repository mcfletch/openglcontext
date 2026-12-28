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

Only a surface that writes all of what it covers goes in by the depth program: a
blended material, a shape that brings a program of its own or sets its own depth
state, a skinned or waving mesh and an octahedral impostor each leave the pre-pass
and are drawn by the lit pass alone. They still test against the depth the
pre-pass wrote, and a masked card that is nearer still writes its own.

An alpha-masked surface (a leaf, a card, a fence) is drawn by the pre-pass in a second
step, with the lit program's own vertex stage and a variant of its fragment stage that
ends once the alpha test is made (``USE_CUTOUT_DEPTH``): the colour read and the test
are the lit draw's, so the depth written is where the lit draw keeps its fragments. A
covered leaf is then rejected by the depth test before the lit fragment shader runs,
and a hole in one costs the colour read. ``drawing.depthPrepass`` of ``cutouts``
switches the step, which needs the lit program to be automatic
(``shaderFeatures`` of ``auto``).

A geometry goes in only if it says its depth draw is the surface its lit draw
makes (``depthMatchesDraw``): a distance-chosen level of detail draws a level the
depth draw does not.

The depth program and the lit program's vertex stage both declare
``invariant gl_Position`` and compute it from the same expression, so a surface
written by one is at the depth the other computes for it.

``drawing.depthPrepass`` (env: ``OPENGLCONTEXT_DEPTH_PREPASS``) switches
it; docs/renderpasses.rst describes when it is used.
"""

from __future__ import annotations

import dataclasses
import time
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Optional

from vrml import cache

from OpenGLContext import renderoptions
from OpenGLContext.render.device import DepthState
from OpenGLContext.render.state import ColorMask
from OpenGLContext.passes.gputimer import GpuTimer
from OpenGLContext.passes.shaderfeatures import depend_on_appearance
from OpenGLContext.passes.trialchoice import Draw, TrialChoice
from OpenGLContext.scenegraph import rendermodes
from OpenGLContext.scenegraph.physicalmaterial import (
    appearance_alpha, pbr_material, two_sided,
)

if TYPE_CHECKING:
    from OpenGLContext.passes.renderstats import RenderStats
    from OpenGLContext.passes.shaderpass import SceneShaderProgram

__all__ = [
    'CUTOUT_MINIMUM', 'DepthPrepassMixin', 'PREPASS_ARMS', 'PREPASS_MINIMUM', 'cutout_shape', 'depth_geometry',
    'writes_cutout_surface',
    'writes_whole_surface',
]

#: Fewer shapes than this leave too little hidden surface for a second pass over
#: them to pay for the draws it makes.
PREPASS_MINIMUM = 32

#: Fewer alpha-masked shapes than this are left to the lit pass alone.
CUTOUT_MINIMUM = 4

#: The forms of the pre-pass ``drawing.depthPrepass`` of ``auto`` chooses among: none, the opaque surfaces, and those
#: and the alpha-masked ones.
PREPASS_ARMS = ('off', 'opaque', 'cutouts')

#: The polygon offset the depth is written behind its surface by, as ``glPolygonOffset`` takes it. The lit
#: draw of a surface computes the depth the depth draw did (both vertex stages declare ``invariant
#: gl_Position`` from one expression), so any offset past zero puts it nearer than what the pre-pass wrote.
OFFSET_FACTOR = 1.0
OFFSET_UNITS = 2.0

_KEY = 'depth-prepass'
_CUTOUT_KEY = 'depth-prepass-cutout'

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
    return _held(appearance, _KEY, 'OPAQUE')


def writes_cutout_surface(appearance: Any) -> bool:
    """Whether a surface drawn with ``appearance`` is an alpha-masked one the pre-pass can draw

    What :func:`writes_whole_surface` asks of an opaque surface, of one whose ``alphaMode`` is ``MASK``.
    """
    return _held(appearance, _CUTOUT_KEY, 'MASK')


def _held(appearance: Any, key: str, mode: str) -> bool:
    from vrml import node
    if not appearance:
        return mode == 'OPAQUE'
    if not isinstance(appearance, node.Node):
        return _compute(appearance, mode)
    holder = cache.CACHE.getHolder(appearance, key)
    if holder is None or holder.data is None:
        holder = cache.CACHE.holder(appearance, [_compute(appearance, mode)], key)
        depend_on_appearance(holder, appearance)
    answer: bool = holder.data[0]
    return answer


def _compute(appearance: Any, mode: str) -> bool:
    if getattr(appearance, 'bringsProgram', False) or rendermodes.has_modes(appearance):
        return False
    if appearance_alpha(appearance)[0] != mode:
        return False
    if two_sided(appearance):
        return False
    material = pbr_material(appearance)
    return not (float(getattr(material, 'transparency', 0.0) or 0.0) > 0.0
                or float(getattr(material, 'transmission', 0.0) or 0.0) > 0.0
                or int(getattr(material, 'octahedralViews', 0) or 0) > 0)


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


def cutout_shape(shape: Any, shape_class: Any) -> bool:
    """Whether ``shape`` is an alpha-masked shape the pre-pass draws with the lit program's cutout variant

    The shape is drawn as the lit pass draws it, so any geometry goes in that the lit pass draws with the pass's
    program, other than a skinned or waving mesh.
    """
    if not isinstance(shape, shape_class) or shape.shadowOnly or not shape.objectsReady:
        return False
    geometry = shape.geometry
    if not geometry or getattr(geometry, 'drawsOwnProgram', False):
        return False
    if getattr(geometry, 'waveStyle', None) or getattr(geometry, 'skin_joints', None) is not None:
        return False
    return writes_cutout_surface(shape.drawnAppearance)


class DepthPrepassMixin:
    """The pass's side of the depth pre-pass: which shapes, drawn how, and when it is worth it"""

    if TYPE_CHECKING:
        pipeline: Any
        shader_program: Optional[SceneShaderProgram]
        projection: Any
        matrix: Any
        stats: RenderStats
        clipPlanes: Any
        viewerEyes: Optional[list[Any]]
        viewCopies: int

        def frameShading(self) -> str: ...

        def renderFailed(self, where: str, node: Any, err: BaseException) -> None: ...
        def recoverFromFailedDraw(self, shader: Any) -> None: ...

    #: The form of the pre-pass the opaque draws now under way are given by ``drawing.depthPrepass`` of ``auto``, or
    #: None.
    _prepass_arm: Optional[str] = None
    _prepass_choice: Optional[TrialChoice] = None
    _prepass_timer: Optional[GpuTimer] = None
    _prepass_readings = 0

    def depthPrepassAutoEnabled(self) -> bool:
        """Whether the form of the pre-pass is chosen by timing: ``drawing.depthPrepass`` of ``auto``"""
        return renderoptions.option_choice(self, 'drawing.depthPrepass') == 'auto'

    def beginPrepassTrial(self) -> Optional[tuple[Draw, float, bool]]:
        """Give the opaque draws of a frame the form of the pre-pass to be timed with, and start timing them

        Only where ``drawing.depthPrepass`` of ``auto`` is on and the frame can take a pre-pass. The GPU's reading of an
        earlier stretch is handed to the choice here. Returns what :meth:`endPrepassTrial` is given, or None where
        nothing is timed.
        """
        self._prepass_arm = None
        if not self.depthPrepassAutoEnabled() or not self.depthPrepassPossible():
            return None
        choice = self._prepass_choice
        if choice is None:
            choice = self._prepass_choice = TrialChoice(PREPASS_ARMS)
        draw = choice.next_frame()
        self._prepass_arm = draw.arm
        timing = False
        timer = self._prepass_timer
        if timer is None:
            timer = self._prepass_timer = GpuTimer()
        if timer.timeable() and not GpuTimer.busy():
            timer.begin(tag=draw)
            timing = True
            if timer.reading != self._prepass_readings and timer.milliseconds is not None:
                self._prepass_readings = timer.reading
                choice.record_gpu(timer.tag, timer.milliseconds)
        return draw, time.perf_counter(), timing

    def endPrepassTrial(self, stretch: Optional[tuple[Draw, float, bool]]) -> None:
        """Stop the timing :meth:`beginPrepassTrial` began, and give the choice the main-thread time of the stretch"""
        self._prepass_arm = None
        if stretch is None:
            return
        draw, started, timing = stretch
        if timing and self._prepass_timer is not None:
            self._prepass_timer.end()
        if self._prepass_choice is not None:
            self._prepass_choice.record_cpu(draw, (time.perf_counter() - started) * 1000.0)

    def depthPrepassEnabled(self) -> bool:
        """Whether the definition (or ``OPENGLCONTEXT_DEPTH_PREPASS``) allows a pre-pass"""
        if self._prepass_arm is not None:
            return self._prepass_arm != 'off'
        return renderoptions.option_choice(self, 'drawing.depthPrepass') in ('opaque', 'cutouts')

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

    def depthPrepassCutoutsEnabled(self) -> bool:
        """Whether the pre-pass draws the alpha-masked surfaces too"""
        if self._prepass_arm is not None:
            return self._prepass_arm == 'cutouts'
        return renderoptions.option_choice(self, 'drawing.depthPrepass') != 'opaque'

    def renderDepthPrepass(self, records: Sequence[Any]) -> int:
        """Write the depth of every opaque record the pre-pass can draw; the count drawn

        The depth goes in behind its surface by :data:`OFFSET_FACTOR` and
        :data:`OFFSET_UNITS`; the depth function is the frame's own. Where fewer
        than :data:`PREPASS_MINIMUM` shapes qualify, or the frame cannot take a
        pre-pass, it draws nothing. The alpha-masked records follow
        (:meth:`renderCutoutDepth`).
        """
        if not self.depthPrepassEnabled() or not self.depthPrepassPossible():
            return 0
        from OpenGLContext.scenegraph.shape import Shape
        chosen = []
        for record in records:
            geometry = depth_geometry(record[5], Shape)
            if geometry is not None:
                chosen.append((record, geometry))
        drawn = 0
        if len(chosen) >= PREPASS_MINIMUM:
            self._drawDepth(chosen)
            drawn = len(chosen)
        if self.depthPrepassCutoutsEnabled():
            drawn += self.renderCutoutDepth(records, Shape)
        self.stats.prepass += drawn
        return drawn

    def _drawDepth(self, chosen: Sequence[tuple[Any, Any]]) -> None:
        shader = self.shader_program
        assert shader is not None, 'a pre-pass is made with the pass program'
        depth_program = shader.use_depth()
        pipeline = self.pipeline
        before = pipeline.snapshot()
        writing = before.but(
            color_mask=ColorMask.NONE,
            depth=dataclasses.replace(
                before.depth or DepthState(), bias=int(OFFSET_UNITS), slope_bias=OFFSET_FACTOR))
        begin = getattr(shader, 'beginDrawQueue', None)
        if begin is not None:
            begin()
        with pipeline.scoped(writing):
            try:
                for record, geometry in chosen:
                    self.matrix = record[1]
                    shader.set_matrices(record[1], self.projection, program=depth_program)
                    try:
                        geometry.depthDraw(self)
                    except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                        self.renderFailed('depth pre-pass', geometry, err)
                        self.recoverFromFailedDraw(shader)
                        shader.use_depth()
            finally:
                # Made while the offset is still on: what the queue holds is the pre-pass's
                end_queue = getattr(shader, 'endDrawQueue', None)
                if end_queue is not None:
                    end_queue()

    def renderCutoutDepth(self, records: Sequence[Any], shape_class: Any) -> int:
        """Write the depth of the alpha-masked records, each drawn as the lit pass draws it with the program that ends
        after its alpha test; the count drawn

        The offset and the depth function are those of :meth:`renderDepthPrepass`. Nothing is drawn where fewer
        than :data:`CUTOUT_MINIMUM` records qualify or the lit program is not automatic. A shape whose variant is
        not made yet is drawn with the full program, colours masked off.
        """
        from OpenGLContext.passes.variantdraw import CutoutDepthSelection
        chosen = [record for record in records if cutout_shape(record[5], shape_class)]
        shader = self.shader_program
        if len(chosen) < CUTOUT_MINIMUM or shader is None:
            return 0
        selection = CutoutDepthSelection.for_depth(self, shader)
        if selection is None:
            return 0
        rank: dict[Any, int] = {}
        keyed = []
        for record in chosen:
            variant = selection.variant_of(record[5])
            keyed.append((rank.setdefault(variant, len(rank)), record, variant))
        keyed.sort(key=lambda item: item[0])
        shader.use(lit=True)
        pipeline = self.pipeline
        before = pipeline.snapshot()
        writing = before.but(
            color_mask=ColorMask.NONE,
            depth=dataclasses.replace(
                before.depth or DepthState(), bias=int(OFFSET_UNITS), slope_bias=OFFSET_FACTOR))
        selection.begin()
        begin = getattr(shader, 'beginDrawQueue', None)
        if begin is not None:
            begin()
        with pipeline.scoped(writing):
            try:
                for _rank, record, variant in keyed:
                    program = selection.select(variant)
                    self.matrix = record[1]
                    self.renderPath = record[4]
                    shader.set_matrices(record[1], self.projection, program=program)
                    try:
                        record[5].Render(mode=self)
                    except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                        self.renderFailed('cutout depth pre-pass', record[5], err)
                        self.recoverFromFailedDraw(shader)
            finally:
                end_queue = getattr(shader, 'endDrawQueue', None)
                if end_queue is not None:
                    end_queue()
                selection.finish()
        return len(keyed)
