"""Reflections traced in the frame's depth, and applied to the lit colour.

:class:`ScreenSpaceReflections` runs after the lit pass on the G-buffer it wrote
(:mod:`OpenGLContext.passes.gbuffer`):

1. The depth becomes a nearest-depth pyramid (:mod:`OpenGLContext.passes.hiz`).
2. ``shaders/ssr_trace.frag`` sends one ray a pixel at half resolution: a GGX visible-normal sample reflected
   about the surface, stepped through the pyramid, its hit shaded with the previous frame's colour taken where
   the hit was a frame ago. A hit is checked against the previous frame's pyramid. A miss has coverage 0.
3. ``shaders/ssr_resolve.frag`` filters the rays, radiance and coverage together, over a radius that grows with
   roughness, and blends the result with the frame before.
4. ``shaders/ssr_apply.frag`` replaces the covered part of the image-based specular light by what the rays found,
   and leaves what is not covered for ambient occlusion to scale.

A frame with no frame before it traces nothing. A surface rougher than ``max_roughness``, a planar reflector
and a pixel no PBR draw wrote are left as the lit pass made them.
"""
from __future__ import annotations

import logging
from typing import Optional

import numpy as np

from OpenGLContext.passes.gbuffer import GBufferTextures
from OpenGLContext.passes.hiz import HiZ
from OpenGLContext.passes.shadersource import preprocess_shader
from OpenGLContext.render import blocks, draws, programs, resources, targets, uniforms
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import (
    ColorOps, DepthState, FilterMode, MipmapMode, PrimitiveTopology, SamplerDescription, TextureDescription,
    TextureFormat, TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject, VertexArrayObject
from OpenGLContext.render.targets import RenderTarget

log = logging.getLogger(__name__)

__all__ = ['ScreenSpaceReflections', 'DEFAULT_THICKNESS', 'DEFAULT_REACH']

#: How far behind a surface a ray may be and still hit it, in metres.
DEFAULT_THICKNESS = 0.5
#: How far a ray goes, in metres.
DEFAULT_REACH = 100.0

#: The steps a trace takes through the pyramid at most.
_ITERATIONS = 48
#: The share of the filtered result a new frame has once there is a history.
_NEW_FRAME = 0.3


def _texture(width: int, height: int, format: TextureFormat = TextureFormat.RGBA16_FLOAT,
             filter: FilterMode = FilterMode.LINEAR) -> TextureObject:
    texture = resources.create_texture(TextureDescription(
        width, height, format, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(
        filter, filter, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.unbind()
    return texture


class ScreenSpaceReflections:
    """The trace, the filter and the correction of one view's frames, and the colour of the frame before."""

    def __init__(self) -> None:
        self._programs: dict[str, int] = {}
        self._vao: Optional[VertexArrayObject] = None
        #: The pyramid of this frame and of the frame before: the second is what a hit is checked against.
        self._hizs = (HiZ(), HiZ())
        self._hiz_index = 0
        self._block = uniforms.BlockState(blocks.SSR, records=4)
        self._size: Optional[tuple[int, int]] = None
        self._textures: dict[str, TextureObject] = {}
        self._targets: dict[str, RenderTarget] = {}
        #: Which of the two filtered textures the next resolve writes, the other being the one before.
        self._write = 0
        self._has_history = False
        self._previous_projection: Optional[np.ndarray] = None

    # -- set up --------------------------------------------------------------
    def _build(self, name: str, fragment: str, units: dict[str, int]) -> None:
        self._programs[name] = programs.build_program(
            vertex=preprocess_shader('fullscreen.vert'), fragment=preprocess_shader(fragment),
            label='reflection ' + name).id
        uniforms.set_sampler_units(self._programs[name], units)

    def _ensure_programs(self) -> None:
        if not self._programs:
            self._build('trace', 'ssr_trace.frag', {
                'sceneDepth': 0, 'gNormal': 1, 'gSurface': 2, 'pyramid': 3, 'previousColour': 4,
                'previousDepth': 5})
            self._build('resolve', 'ssr_resolve.frag', {
                'sceneDepth': 0, 'gNormal': 1, 'gSurface': 2, 'traced': 3, 'previous': 4})
            self._build('apply', 'ssr_apply.frag', {
                'scene': 0, 'gSurface': 1, 'gAmbientSpecular': 2, 'gSpecularWeight': 3, 'reflection': 4,
                'sceneDepth': 5, 'gNormal': 6})
            self._build('copy', 'copy.frag', {'source': 0})
            self._vao = resources.create_vertex_array()

    def _ensure(self, size: tuple[int, int]) -> None:
        """The programs, and the targets of a frame ``size`` pixels across and high, made if need be."""
        self._ensure_programs()
        if self._size == size:
            return
        if self._size is not None:
            # a resize: what was kept is of another size's frame
            self._has_history = False
            self._previous_projection = None
        self._release_targets()
        width, height = size
        half = (max(1, (width + 1) // 2), max(1, (height + 1) // 2))
        sizes = {'traced': half, 'filtered0': half, 'filtered1': half, 'corrected': size, 'specular': size}
        for name, extent in sizes.items():
            self._textures[name] = _texture(*extent)
        for name in ('traced', 'filtered0', 'filtered1'):
            self._targets[name] = targets.create_target([TextureTarget(self._textures[name])], None, 'reflection ' + name)
        self._targets['apply'] = targets.create_target(
            [TextureTarget(self._textures['corrected']), TextureTarget(self._textures['specular'])], None,
            'reflection apply')
        self._size = size
        self._write = 0

    # -- the frame -------------------------------------------------------------
    def apply(self, scene: TextureObject, depth: TextureObject, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray, model_projection: np.ndarray, max_roughness: float,
              thickness: float = DEFAULT_THICKNESS, reach: float = DEFAULT_REACH, frame: int = 0,
              ambient_specular: Optional[TextureObject] = None) -> tuple[TextureObject, TextureObject]:
        """``scene`` with its reflections traced, and the image-based specular light they leave uncovered.

        ``projection`` is what the frame was drawn with and ``model_view`` and ``model_projection`` the
        camera's world-to-eye and world-to-clip matrices, in the row-vector convention, without jitter. Both
        textures answered are valid until the next call.
        """
        size = gbuffer.size
        self._ensure(size)
        current_hiz = self._hizs[self._hiz_index]
        pyramid = current_hiz.build(depth, size)
        usable = self._has_history and self._previous_projection is not None
        eye_to_previous = np.identity(4)
        if usable:
            assert self._previous_projection is not None
            eye_to_previous = np.linalg.inv(np.asarray(model_view, dtype='d')) @ self._previous_projection
        width, height = size
        traced = self._textures['traced']
        block = self._block
        block.set('invProjection', np.linalg.inv(np.asarray(projection, dtype='d')))
        block.set('projection', np.asarray(projection, dtype='d'))
        block.set('eyeToPrevious', eye_to_previous)
        block.set('params', (max_roughness, thickness, float(frame % 64), reach))
        block.set('sizes', (1.0 / width, 1.0 / height, 1.0 / traced.width, 1.0 / traced.height))
        block.set('history', (1.0 if usable else 0.0, float(_ITERATIONS), float(current_hiz.levels), _NEW_FRAME))

        # With no frame before, the trace stops at its first test and reads neither history texture
        history = self._textures.get('history', scene)
        earlier = self._hizs[1 - self._hiz_index]
        history_depth = earlier._texture if usable and earlier._texture is not None else pyramid  # noqa: SLF001 the pyramid's own texture
        self._run('trace', self._targets['traced'], traced,
                  [depth, gbuffer.normal, gbuffer.surface, pyramid, history, history_depth])
        previous = self._textures['filtered%d' % (1 - self._write)]
        written = self._textures['filtered%d' % self._write]
        self._run('resolve', self._targets['filtered%d' % self._write], written,
                  [depth, gbuffer.normal, gbuffer.surface, traced, previous])
        probe = ambient_specular if ambient_specular is not None else gbuffer.ambient_specular
        self._run('apply', self._targets['apply'], self._textures['corrected'],
                  [scene, gbuffer.surface, probe, gbuffer.specular_weight, written, depth, gbuffer.normal])
        self._write = 1 - self._write
        self._hiz_index = 1 - self._hiz_index
        return self._textures['corrected'], self._textures['specular']

    def remember(self, shown: TextureObject, model_projection: np.ndarray) -> None:
        """Keep ``shown``, the finished colour of the frame, for the next frame's rays to read.

        The frame's depth is kept as its pyramid, which :meth:`apply` has built and keeps beside the next frame's.
        """
        self._ensure_programs()
        self._keep('history', shown, TextureFormat.RGBA16_FLOAT, FilterMode.LINEAR)
        self._previous_projection = np.asarray(model_projection, dtype='d')
        self._has_history = True

    def _keep(self, name: str, source: TextureObject, format: TextureFormat, filter: FilterMode) -> None:
        """Copy ``source`` to the history texture ``name``, made at its size where there is none or it is another."""
        held = self._textures.get(name)
        if held is None or (held.width, held.height) != (source.width, source.height):
            for each in (self._targets.pop(name, None), held):
                if each is not None:
                    each.delete()
            held = self._textures[name] = _texture(source.width, source.height, format, filter)
            self._targets[name] = targets.create_target([TextureTarget(held)], None, 'reflection ' + name)
        self._run('copy', self._targets[name], held, [source])

    def _run(self, name: str, target: RenderTarget, output: TextureObject, inputs: list[TextureObject]) -> None:
        assert self._vao is not None
        pipeline = render_state.cache()
        before = pipeline.snapshot()
        pipeline.apply(before.but(depth=None, blend=None))
        self._vao.bind()
        clears = [ColorOps(clear=(0.0, 0.0, 0.0, 0.0))] * len(target.colors)
        with target.begin(clears, viewport=(0, 0, output.width, output.height)):
            programs.use_program(self._programs[name])
            for unit, texture in enumerate(inputs):
                texture.bind(unit)
            if name != 'copy':
                self._block.commit()
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        resources.unbind_vertex_array()
        programs.use_program(0)
        resources.select_texture_unit(0)
        pipeline.apply(before.but(depth=before.depth or DepthState()))

    # -- clean up ----------------------------------------------------------------
    def release(self) -> None:
        """Give back every GL object; the next call makes them again."""
        self._release_targets(history=True)
        self._has_history = False
        for pyramid in self._hizs:
            pyramid.release()
        self._block.release()
        held, self._programs = self._programs, {}
        for program in held.values():
            try:
                programs.delete_program(program)
            except Exception:
                log.debug('deleting a reflection program failed', exc_info=True)
        vao, self._vao = self._vao, None
        if vao is not None:
            try:
                vao.delete()
            except Exception:
                log.debug('deleting the reflection vertex array failed', exc_info=True)

    def _release_targets(self, history: bool = False) -> None:
        """The targets of the frame's size; the history, which has sizes of its own, only where ``history`` says."""
        kept = [] if history else [name for name in self._textures if name.startswith('history')]
        held_targets = {name: each for name, each in self._targets.items() if name not in kept}
        held_textures = {name: each for name, each in self._textures.items() if name not in kept}
        self._targets = {name: self._targets[name] for name in kept if name in self._targets}
        self._textures = {name: self._textures[name] for name in kept}
        self._size = None
        for target in held_targets.values():
            try:
                target.delete()
            except Exception:
                log.debug('deleting a reflection target failed', exc_info=True)
        for texture in held_textures.values():
            try:
                texture.delete()
            except Exception:
                log.debug('deleting a reflection texture failed', exc_info=True)
