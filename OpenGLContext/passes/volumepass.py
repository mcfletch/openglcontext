"""The render pass's side of X3D volume rendering

A volume (:mod:`OpenGLContext.scenegraph.volumedata`) is drawn with the
blended geometry by marching rays through its voxels in its own program
(``volume.vert``, ``volume.frag``). The pass provides what that needs:

- :meth:`VolumePassMixin.opaqueDepth`: the opaque scene's depth as a texture
  the view's size, copied from the depth buffer the first time a draw of the
  transparent phase asks for it, so a ray stops at the first opaque surface;
- :meth:`VolumePassMixin.volumePrograms`: the programs, one for each
  :attr:`~OpenGLContext.scenegraph.volumestyles.Plan.signature`, compiled
  the first time a plan asks and kept, and the box every volume is drawn as.

:func:`draw` draws one volume with the pass's phase state put back after.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import frameblocks, frameplan, tonemapping
from OpenGLContext.passes.volumemath import (
    CUBE as _CUBE, MAX_LIGHTS, MAX_STEPS, STEP, block_fields, box_corners, box_size)
from OpenGLContext.passes.disposal import PassResources, let_go
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import programs as render_programs
from OpenGLContext.render import resources, uniforms
from OpenGLContext.render import targets as render_targets
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import CompareFunction, DepthState, FrontFace, PrimitiveTopology
from OpenGLContext.render.state import BLEND_ALPHA, ColorMask
from OpenGLContext.render.device import (
    BufferUsage, FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureKind,
    TextureTarget, TextureUsage, UniformBlockLayout, VertexFormat, WrapMode,
)
from OpenGLContext.render.resources import BufferObject, TextureObject, VertexArrayObject
from OpenGLContext.scenegraph.vertexsemantics import LOC_POSITION
from OpenGLContext.render import draws
from OpenGLContext.render.backend import current_gl

__all__ = ['MAX_STEPS', 'box_corners', 'box_size', 'OpaqueDepth', 'OpaqueDepths', 'VolumePassMixin', 'VolumePrograms',
           'draw', 'frame_lights',
           'upload_frame_lights']

log = logging.getLogger(__name__)

#: The texture units: the voxels, the opaque depth, then the plan's textures.
VOLUME_UNIT = 0
DEPTH_UNIT = 1
FIRST_STYLE_UNIT = 2
#: Volumes a frame may draw before the block's ring starts over.
_RING_RECORDS = 16


class OpaqueDepth:
    """A depth texture one view's size, holding a copy of the depth buffer

    The texture is made at the first :meth:`capture`, in the format of the depth being copied, so the copy is
    a depth blit between two framebuffers of one format, made by the GPU's own blit engine. A source whose
    format is not one a texture holds, or a context that blits nothing (``blit`` false), is copied with
    ``glCopyTexSubImage2D`` into a ``DEPTH24`` texture.
    """

    def __init__(self, width: int, height: int, blit: bool = True) -> None:
        self.width, self.height = max(1, int(width)), max(1, int(height))
        self.blit = blit
        self.format: Optional[TextureFormat] = None
        self.texture: Optional[TextureObject] = None
        self._target: Optional[Any] = None
        self._blits = 0

    def _make(self, format: TextureFormat) -> None:
        """The texture, in ``format``, and the target a blit writes it through"""
        self._drop()
        self.format = format
        self.texture = texture = resources.create_texture(TextureDescription(
            self.width, self.height, format,
            TextureUsage.SAMPLED | TextureUsage.RENDER | TextureUsage.COPY_DST))
        texture.set_sampling(SamplerDescription(
            FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
            WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
        texture.unbind()

    def _drop(self) -> None:
        target, self._target = self._target, None
        if target is not None:
            target.delete()
        texture, self.texture = self.texture, None
        if texture is not None:
            texture.delete()

    @property
    def blits(self) -> int:
        """How many captures were made by a depth blit rather than a copy"""
        return self._blits

    def capture(self, x: int, y: int) -> None:
        """Copy the read framebuffer's depth, the texture's size from ``(x, y)``"""
        source = render_targets.current_target() if self.blit else None
        wanted = source.depth_format() if source is not None else None
        if self.texture is None or (wanted is not None and wanted != self.format):
            self._make(wanted or TextureFormat.DEPTH24)
        texture = self.texture
        if texture is None:
            return
        try:
            if source is not None and wanted is not None:
                if self._target is None:
                    self._target = render_targets.create_target(
                        [], TextureTarget(texture), 'opaque depth')
                source.blit(self._target, (int(x), int(y), self.width, self.height),
                            (0, 0, self.width, self.height), color=False, depth=True)
                self._blits += 1
            else:
                texture.copy_from_framebuffer(int(x), int(y), self.width, self.height)
        finally:
            texture.unbind()

    @property
    def name(self) -> int:
        """The GL name of the depth texture, 0 once it is released"""
        return 0 if self.texture is None else self.texture.id

    def release(self) -> None:
        self._drop()


class OpaqueDepths:
    """A pass's depth copies, one for each size of view it draws volumes in"""

    def __init__(self, blit: bool = True) -> None:
        self.blit = blit
        self.copies: dict[tuple[int, int], OpaqueDepth] = {}

    def for_view(self, width: int, height: int,
                 sizes: Iterable[tuple[int, int]] = ()) -> OpaqueDepth:
        """The copy for a view ``width`` by ``height``; copies of sizes no view
        in ``sizes`` has are released"""
        key = (max(1, int(width)), max(1, int(height)))
        keep = {(max(1, int(w)), max(1, int(h))) for w, h in sizes} | {key}
        for stale in [size for size in self.copies if size not in keep]:
            self.copies.pop(stale).release()
        found = self.copies.get(key)
        if found is None:
            found = self.copies[key] = OpaqueDepth(*key, blit=self.blit)
        return found

    def release(self) -> None:
        copies, self.copies = self.copies, {}
        for copy in copies.values():
            copy.release()


#: A linked program and the block of values it reads.
Program = tuple[int, uniforms.BlockState]


def _source(plan: Any) -> tuple[str, str]:
    """The vertex and fragment GLSL for a plan"""
    from OpenGLContext.passes.shadersource import preprocess_shader  # noqa: PLC0415 kept with its use
    modes = {'composite': 0, 'projection': 1, 'isosurface': 2}
    defines = [
        '#define MAX_LIGHTS %d' % (MAX_LIGHTS,),
        '#define VOLUME_MODE %d' % (modes[plan.mode],),
        '#define VOLUME_GRADIENT %d' % (int(plan.gradient and plan.mode != 'projection'),),
        '#define VOLUME_SEGMENTED %d' % (int(plan.segmented),),
        '#define VOLUME_SKIP_CLEAR %d' % (int(plan.clearStaysClear),),
        '#define VOLUME_GRADIENT_TEXTURE %d' % (
            int(any(slot.name == 'gradients' for slot in plan.textures)),),
    ]
    fragment = preprocess_shader('volume.frag', defines)
    marker = '// @VOLUME_STYLES@'
    assert marker in fragment
    declaration = uniforms.glsl_block('VolumeBlock', UniformBlockLayout.std140(block_fields(plan)))
    vertex = preprocess_shader('volume.vert').replace('// @VOLUME_BLOCK@', declaration)
    fragment = fragment.replace('// @VOLUME_BLOCK@', declaration)
    return vertex, fragment.replace(marker, plan.source())


class VolumePrograms:
    """The volume programs of one context, by plan signature, and the box they draw"""

    def __init__(self) -> None:
        self.programs: dict[tuple[Any, ...], Optional[Program]] = {}
        self.vao: Optional[VertexArrayObject] = None
        self.buffer: Optional[BufferObject] = None

    def program(self, plan: Any) -> Optional[Program]:
        """The program for ``plan``, linked the first time; None where it will not link"""
        key = plan.signature
        if key in self.programs:
            return self.programs[key]
        found: Optional[Program] = None
        try:
            vertex, fragment = _source(plan)
            name = render_programs.build_program(vertex=vertex, fragment=fragment, label='volume').id
        except (current_gl().api_error, RuntimeError) as err:
            # A compile failure's arguments hold the whole source; the log is first.
            log.error('A volume program would not link: %s',
                      err.args[0] if getattr(err, 'args', None) else err)
        else:
            registry = uniforms.BlockRegistry()
            block = registry.define('VolumeBlock', uniforms.LOCAL_BINDINGS, block_fields(plan))
            uniforms.bind_blocks(name, registry)
            uniforms.set_sampler_units(name, {
                sampler: unit for unit, sampler in enumerate(
                    ['uVolume', 'uSceneDepth'] + [slot.name for slot in plan.textures])})
            found = (name, uniforms.BlockState(block, records=_RING_RECORDS))
        self.programs[key] = found
        return found

    def box(self) -> VertexArrayObject:
        """The vertex array of the unit cube, made the first time"""
        if self.vao is None:
            self.buffer = resources.create_buffer(BufferUsage.VERTEX, data=_CUBE)
            self.vao = resources.create_vertex_array()
            self.vao.attribute(LOC_POSITION, self.buffer, VertexFormat.FLOAT32X3, 12)
            resources.unbind_vertex_array()
        return self.vao

    def release(self) -> None:
        """Delete every program and the box, with their context current"""
        from OpenGLContext.scenegraph.instancedgl import delete_gl  # noqa: PLC0415 kept with its use
        programs, self.programs = self.programs, {}
        for found in programs.values():
            if found is not None:
                found[1].release()
        delete_gl(vaos=[self.vao] if self.vao is not None else [],
                  buffers=[self.buffer] if self.buffer is not None else [],
                  programs=[found[0] for found in programs.values() if found is not None])
        self.vao = self.buffer = None


class VolumePassMixin(PassResources):
    """What a pass gives the volumes it draws: the opaque depth and the programs"""

    #: The view being drawn: x, y, width, height in the window (the pass's).
    viewport: Any

    _opaque_depths: Optional[OpaqueDepths] = None
    #: The depth texture of the transparent phase in progress: None before it
    #: is asked for, 0 where it could not be copied.
    _opaque_depth: Optional[int] = None
    _volume_programs: Optional[VolumePrograms] = None
    #: Whether a failed depth copy has been reported.
    _opaque_depth_failed = False

    def forgetOpaqueDepth(self) -> None:
        """Copy the depth again at the next :meth:`opaqueDepth`: the transparent
        phase of a view is starting"""
        self._opaque_depth = None

    def opaqueDepthBlitEnabled(self) -> bool:
        """Whether the depth copy is made by a depth blit where the source's format allows one"""
        return renderoptions.option_flag(self, 'drawing.opaqueDepthBlit')

    def opaqueDepth(self) -> int:
        """The opaque scene's depth for the view being drawn, as a texture; 0 without

        Copied from the read framebuffer the first time it is asked for in
        each transparent phase. The transparent phase writes no depth, so the
        copy holds the opaque geometry alone.
        """
        if self._opaque_depth is not None:
            return self._opaque_depth
        x, y, width, height = (int(value) for value in self.viewport)
        if self._opaque_depths is None:
            self._opaque_depths = OpaqueDepths(self.opaqueDepthBlitEnabled())
        sizes = [(frame.rect[2], frame.rect[3]) for frame in getattr(self, 'viewFrames', ())]
        copy = self._opaque_depths.for_view(width, height, sizes)
        try:
            copy.capture(x, y)
        except render_backend.current_gl().api_error as err:
            if not self._opaque_depth_failed:
                self._opaque_depth_failed = True
                log.warning('The depth buffer could not be copied (%s); volumes are drawn'
                            ' over the opaque geometry inside them', err)
            self._opaque_depth = 0
        else:
            self._opaque_depth = copy.name
        return self._opaque_depth

    def volumePrograms(self) -> VolumePrograms:
        """The volume programs of this pass's context"""
        if self._volume_programs is None:
            self._volume_programs = VolumePrograms()
        return self._volume_programs

    def disposeResources(self) -> None:
        """Release the depth copies and the volume programs"""
        let_go(self, '_opaque_depths')
        let_go(self, '_volume_programs')
        self._opaque_depth = None
        super().disposeResources()


# -- drawing ---------------------------------------------------------------------

def upload_frame_lights(mode: Any) -> None:
    """Make the frame's lights, the headlight after them, and the pass's per-draw
    ``lightsOff`` mask the ones every program reads (``LightBlock``)"""
    from OpenGLContext.passes.shaderpass import configure_light_from_node  # noqa: PLC0415 GL module
    lamps = frameblocks.SharedLights()
    lights, headlight = frame_lights(mode)
    for slot, (light, matrix) in enumerate(lights[:MAX_LIGHTS]):
        configure_light_from_node(cast(Any, lamps), slot, light, matrix)
    count = min(len(lights), MAX_LIGHTS)
    if headlight and count < MAX_LIGHTS:
        lamps.set_light(count, 'directional', direction=(0.0, 0.0, -1.0))
        count += 1
    shader = getattr(mode, 'shader_program', None)
    frameblocks.set_lights_off(int(getattr(shader, '_lights_off', 0) or 0))
    frameblocks.set_num_lights(count)


def frame_lights(mode: Any) -> tuple[list[tuple[Any, Any]], bool]:
    """The lights the frame binds, ``(node, eye-space matrix)`` in slot order,
    and whether the headlight follows them

    The shader passes' own list where they made one; otherwise the scene's
    lights under the view's modelview.
    """
    lit = getattr(mode, 'shaderLights', None)
    if lit is not None:
        return list(lit), bool(getattr(mode, 'shaderHeadlight', False))
    lamps = getattr(mode, 'sceneLamps', None)
    if lamps is None:
        return [], False
    found = [(node, matrix) for node, _path, matrix in lamps(mode.getModelView(), MAX_LIGHTS)]
    headlight = getattr(mode, 'hasHeadlight', None)
    return found, bool(headlight(len(found))) if headlight is not None else False


def _fog(mode: Any) -> tuple[int, float, Sequence[float]]:
    """The bound fog's ``(mode, density, colour)`` for the frame"""
    held: Optional[tuple[int, float, Sequence[float]]] = getattr(mode, '_globalFog', None)
    if held is not None:
        return held
    current = getattr(mode, 'currentFog', None)
    path = current() if current is not None else None
    if path is None:
        return 0, 0.0, (0.0, 0.0, 0.0)
    found: tuple[int, float, Sequence[float]] = path[-1].fogParameters(path.transformMatrix())
    return found


def _draw_picked(block: uniforms.BlockState) -> None:
    """The colour draw with the object id masked, then the id and depth draw"""
    from OpenGLContext.passes._flat import (  # noqa: PLC0415 _flat imports this module
        OBJECT_ID_ATTACHMENT, disable_object_id_blend)
    pipeline = render_state.cache()
    # Blending was switched on for every draw buffer; an id is written, not blended.
    disable_object_id_blend()
    pipeline.set_color_mask(ColorMask.NONE, OBJECT_ID_ATTACHMENT)
    try:
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, len(_CUBE))
        pipeline.set_color_mask(ColorMask.ALL, OBJECT_ID_ATTACHMENT)
        pipeline.set_color_mask(ColorMask.NONE, 0)
        pipeline.set_depth(DepthState(True, CompareFunction.LESS_EQUAL))
        block.set('uPickPass', 1)
        block.commit()
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, len(_CUBE))
    finally:
        pipeline.set_color_mask(ColorMask.ALL, 0)
        pipeline.set_color_mask(ColorMask.ALL, OBJECT_ID_ATTACHMENT)
        pipeline.set_depth_write(False)


def draw(mode: Any, plan: Any, voxels: Any, dimensions: Sequence[float],
         textures: Sequence[Any], modelview: Any, pickable: bool = True) -> bool:
    """Draw a volume: ``voxels`` (its data's GL texture) marched by ``plan``

    ``textures`` are the GL textures of the plan's texture slots, in order;
    ``dimensions`` the box's size. In a frame that picks, a ``pickable``
    volume is drawn a second time into the pick's object id and depth, at
    the first sample where it is half opaque. Returns whether it drew.
    Restores the pass's program, blending, depth test and face culling.
    """
    from OpenGLContext.passes.instancing import set_cull_state  # noqa: PLC0415 GL module
    programs = mode.volumePrograms()
    found = programs.program(plan)
    if found is None:
        return False
    program, block = found
    depth = mode.opaqueDepth()
    previous = mode.current_program() if hasattr(mode, 'current_program') else 0
    size = box_size(dimensions)
    if size is None:
        return False
    modelview = np.asarray(modelview, np.float64)
    projection = np.asarray(mode.projection, np.float64)
    try:
        inverse = np.linalg.inv(modelview)
        unprojection = np.linalg.inv(projection)
    except np.linalg.LinAlgError:
        return False
    render_programs.use_program(program)
    pipeline = render_state.cache()
    before = pipeline.snapshot()
    try:
        block.set('uModelView', modelview)
        block.set('uProjection', projection)
        block.set('uInverseModelView', inverse)
        block.set('uInverseProjection', unprojection)
        block.set('uDimensions', size)
        block.set('uVoxels', [float(value) for value in voxels.size])
        block.set('uViewport', [float(value) for value in mode.viewport])
        block.set('uHasSceneDepth', int(bool(depth)))
        block.set('uStep', STEP)
        block.set('uMaxSteps', MAX_STEPS)
        block.set('hdrOutput', int(frameplan.plan_of(mode).hdr))
        block.set('uPickPass', 0)
        tonemapping.commit_display(tonemapping.frame_display(mode))
        shader = getattr(mode, 'shader_program', None)
        block.set('objectId', int(getattr(shader, '_current_object_id', 0) or 0))
        fog_mode, density, colour = _fog(mode)
        frameblocks.commit_fog(fog_mode, density, colour)
        if plan.lights:
            upload_frame_lights(mode)
        for name, value in plan.values().items():
            block.set(name, value)
        block.commit()
        resources.bind_texture(TextureKind.TEXTURE_3D, voxels.texture, VOLUME_UNIT)
        resources.bind_texture(TextureKind.TEXTURE_2D, depth, DEPTH_UNIT)
        for unit, texture in enumerate(textures, FIRST_STYLE_UNIT):
            resources.bind_texture(TextureKind.TEXTURE_3D, texture.texture, unit)
        resources.select_texture_unit(0)
        # The back faces, depth test off: the march finds the box and the
        # opaque surfaces itself, and the camera may be inside the box.
        set_cull_state(mode, True, FrontFace.CW)
        pipeline.set_depth(None)
        pipeline.set_blend(BLEND_ALPHA)
        programs.box().bind()
        picking = bool(getattr(shader, '_pick_active', False)) and pickable
        if picking:
            _draw_picked(block)
        else:
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, len(_CUBE))
    finally:
        resources.unbind_vertex_array()
        pipeline.apply(pipeline.snapshot().but(depth=before.depth or DepthState(), blend=before.blend))
        set_cull_state(mode, False, FrontFace.CCW)
        for unit in range(FIRST_STYLE_UNIT + len(textures) - 1, -1, -1):
            resources.bind_texture(TextureKind.TEXTURE_2D if unit == DEPTH_UNIT else TextureKind.TEXTURE_3D, 0, unit)
        render_programs.use_program(previous)
    return True
