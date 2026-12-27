"""Diffuse bounce light gathered from the frame's own picture, and applied to the lit colour.

:class:`ScreenSpaceGI` runs after the lit pass on the G-buffer it wrote (:mod:`OpenGLContext.passes.gbuffer`):

1. ``shaders/ssgi_trace.frag`` searches two screen-space slices through each pixel, at half the scene's size, the way
   ambient occlusion does. A sample above the horizon found so far is a surface the pixel sees, and lends the
   colour it had a frame ago (:class:`~OpenGLContext.passes.framehistory.FrameHistory`), weighted by its cosines with
   the normals and by distance. The estimate is the mean radiance seen, multiplied by the coverage: the share of
   the pixel's cosine-weighted hemisphere that was seen.
2. ``shaders/ssgi_resolve.frag`` filters the estimates, radiance and coverage together, and blends them with the
   frame before.
3. ``shaders/ssgi_apply.frag`` replaces the covered share of the pixel's image-based diffuse light by the seen
   colour times the surface's diffuse colour, and leaves the rest for ambient occlusion to scale.

A view that stays as it is wants :data:`SETTLE_FRAMES` frames for the filter to average out
(:class:`BounceSettling`).

A frame with no frame before it gathers nothing. A pixel no PBR draw wrote (surface class 0) is left as it was.
"""
from __future__ import annotations

import logging
import math
from typing import Optional

import numpy as np

from OpenGLContext.passes.framehistory import FrameHistory
from OpenGLContext.passes.gbuffer import GBufferTextures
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

__all__ = ['ScreenSpaceGI', 'BounceSettling', 'DEFAULT_RADIUS', 'NEW_FRAME', 'SETTLE_FRAMES']

#: How far a surface lends its light to another, in metres, where the definition names none.
DEFAULT_RADIUS = 2.0

#: The share of the filtered result a new frame has once there is a history.
NEW_FRAME = 0.25

#: The frames after which the first frame of a still view is at most 1/32 of the filtered result.
SETTLE_FRAMES = math.ceil(math.log(1.0 / 32.0) / math.log(1.0 - NEW_FRAME))


def _texture(width: int, height: int) -> TextureObject:
    texture = resources.create_texture(TextureDescription(
        width, height, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(
        FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.unbind()
    return texture


class BounceSettling:
    """The frames a view still wants for the bounce light to average out."""

    def __init__(self) -> None:
        self._camera: Optional[np.ndarray] = None
        self._still = 0

    def frame(self, camera: np.ndarray) -> None:
        """Count a frame drawn with the row-vector world-to-clip ``camera``, without jitter."""
        camera = np.array(camera, dtype=np.float64)
        stayed = self._camera is not None and bool((np.abs(camera - self._camera) <= 1e-7).all())
        self._still = self._still + 1 if stayed else 0
        self._camera = camera

    @property
    def wanted(self) -> int:
        """The frames still wanted if the view stays as it is; 0 before a frame is counted."""
        return 0 if self._camera is None else max(0, SETTLE_FRAMES - self._still)

    def reset(self) -> None:
        """Forget the view."""
        self._camera = None
        self._still = 0


class ScreenSpaceGI:
    """The search, the filter and the correction of one view's frames."""

    def __init__(self, history: FrameHistory) -> None:
        self.history = history
        self._programs: dict[str, int] = {}
        self._vao: Optional[VertexArrayObject] = None
        self._block = uniforms.BlockState(blocks.SSGI, records=4)
        self._size: Optional[tuple[int, int]] = None
        self._textures: dict[str, TextureObject] = {}
        self._targets: dict[str, RenderTarget] = {}
        self._write = 0
        self._settling = BounceSettling()

    @property
    def converging(self) -> int:
        """The frames a view that stays as it is still wants for the bounce light to average out."""
        return self._settling.wanted

    def settle(self, model_projection: np.ndarray) -> None:
        """Count the frame just applied, drawn with the camera's world-to-clip ``model_projection``."""
        self._settling.frame(model_projection)

    def forget(self) -> None:
        """Count from the start again, and ask for no frames until a frame is applied."""
        self._settling.reset()

    def _build(self, name: str, fragment: str, units: dict[str, int]) -> None:
        self._programs[name] = programs.build_program(
            vertex=preprocess_shader('fullscreen.vert'), fragment=preprocess_shader(fragment),
            label='bounce ' + name).id
        uniforms.set_sampler_units(self._programs[name], units)

    def _ensure(self, size: tuple[int, int]) -> None:
        if not self._programs:
            self._build('trace', 'ssgi_trace.frag', {
                'sceneDepth': 0, 'gNormal': 1, 'gSurface': 2, 'previousColour': 3})
            self._build('resolve', 'ssgi_resolve.frag', {
                'sceneDepth': 0, 'gNormal': 1, 'gSurface': 2, 'traced': 3, 'previous': 4})
            self._build('apply', 'ssgi_apply.frag', {
                'scene': 0, 'sceneDepth': 1, 'gNormal': 2, 'gSurface': 3, 'gAmbientDiffuse': 4,
                'gDiffuseColour': 5, 'bounce': 6})
            self._vao = resources.create_vertex_array()
        if self._size == size:
            return
        self._release_targets()
        self._settling.reset()
        width, height = size
        half = (max(1, (width + 1) // 2), max(1, (height + 1) // 2))
        for name, extent in {'traced': half, 'filtered0': half, 'filtered1': half, 'corrected': size,
                             'diffuse': size}.items():
            self._textures[name] = _texture(*extent)
        for name in ('traced', 'filtered0', 'filtered1'):
            self._targets[name] = targets.create_target([TextureTarget(self._textures[name])], None, 'bounce ' + name)
        self._targets['apply'] = targets.create_target(
            [TextureTarget(self._textures['corrected']), TextureTarget(self._textures['diffuse'])], None, 'bounce apply')
        self._size = size
        self._write = 0

    def apply(self, scene: TextureObject, depth: TextureObject, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray, radius: float = DEFAULT_RADIUS, frame: int = 0,
              ambient_diffuse: Optional[TextureObject] = None) -> tuple[TextureObject, TextureObject]:
        """``scene`` with the bounce light of what is on screen, and the image-based diffuse light it leaves uncovered.

        ``projection`` is what the frame was drawn with and ``model_view`` the camera's world-to-eye matrix, in the
        row-vector convention, without jitter. ``ambient_diffuse`` is the diffuse light to replace where it is not the
        G-buffer's. Both textures answered are valid until the next call.
        """
        size = gbuffer.size
        self._ensure(size)
        found = self.history.eye_to_previous(model_view)
        previous_colour = self.history.texture
        usable = found is not None and previous_colour is not None
        width, height = size
        traced = self._textures['traced']
        block = self._block
        block.set('invProjection', np.linalg.inv(np.asarray(projection, dtype='d')))
        block.set('eyeToPrevious', found if found is not None else np.identity(4))
        block.set('params', (radius, float(frame % 64), 1.0 if usable else 0.0, NEW_FRAME))
        block.set('sizes', (1.0 / width, 1.0 / height, 1.0 / traced.width, 1.0 / traced.height))
        block.set('projection', (float(projection[0][0]), float(projection[1][1]), 0.0, 0.0))

        self._run('trace', self._targets['traced'], traced,
                  [depth, gbuffer.normal, gbuffer.surface, previous_colour if previous_colour is not None else scene])
        previous = self._textures['filtered%d' % (1 - self._write)]
        written = self._textures['filtered%d' % self._write]
        self._run('resolve', self._targets['filtered%d' % self._write], written,
                  [depth, gbuffer.normal, gbuffer.surface, traced, previous])
        probe = ambient_diffuse if ambient_diffuse is not None else gbuffer.ambient_diffuse
        self._run('apply', self._targets['apply'], self._textures['corrected'],
                  [scene, depth, gbuffer.normal, gbuffer.surface, probe, gbuffer.diffuse_colour, written])
        self._write = 1 - self._write
        return self._textures['corrected'], self._textures['diffuse']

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
            self._block.commit()
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        resources.unbind_vertex_array()
        programs.use_program(0)
        resources.select_texture_unit(0)
        pipeline.apply(before.but(depth=before.depth or DepthState()))

    def release(self) -> None:
        """Give back every GL object; the next call makes them again."""
        self._release_targets()
        self._settling.reset()
        self._block.release()
        held, self._programs = self._programs, {}
        for program in held.values():
            try:
                programs.delete_program(program)
            except Exception:
                log.debug('deleting a bounce program failed', exc_info=True)
        vao, self._vao = self._vao, None
        if vao is not None:
            try:
                vao.delete()
            except Exception:
                log.debug('deleting the bounce vertex array failed', exc_info=True)

    def _release_targets(self) -> None:
        held_targets, self._targets = self._targets, {}
        held_textures, self._textures = self._textures, {}
        self._size = None
        for target in held_targets.values():
            try:
                target.delete()
            except Exception:
                log.debug('deleting a bounce target failed', exc_info=True)
        for texture in held_textures.values():
            try:
                texture.delete()
            except Exception:
                log.debug('deleting a bounce texture failed', exc_info=True)
