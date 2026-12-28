"""Screen-space reflections on a render device: the pyramid, the trace, the filter and the correction of one view's
frames.

The draws of :class:`~OpenGLContext.passes.screenspacereflections.ScreenSpaceReflections`, in Slang, on the G-buffer of
:mod:`OpenGLContext.passes.device.gbuffertargets`:

1. ``shaders/slang/hiz.slang`` makes the nearest-depth pyramid of the frame's depth (:class:`DepthPyramid`), from half
   its size, a level a draw.
2. ``shaders/slang/ssr_trace.slang`` sends one ray a pixel at half resolution through it, and shades the hit with the
   previous frame's colour. A hit is checked against the previous frame's pyramid.
3. ``shaders/slang/ssr_resolve.slang`` filters the rays, radiance and coverage together at the rays' size, and blends
   them with the frame before.
4. ``shaders/slang/ssr_apply.slang`` replaces the covered share of the image-based specular light by what the rays
   found. What it leaves for ambient occlusion to scale is the uncovered share, or with traced rays only that of
   surfaces too rough to send one, a traced ray that leaves the scene bringing the sky it went toward.

A frame whose reflections are traced by ray query (:mod:`~OpenGLContext.passes.device.rayreflections`) has its rays from
that pass in place of the second step, and traces them with or without a frame before.

A frame with no frame before it traces nothing in the pyramid. The frame before is a
:class:`~OpenGLContext.passes.device.colorhistory.ColorHistory`, which the pass shares with the other passes that read
it, and its pyramid, which the pass keeps beside this frame's. The pyramid's rows are counted from the bottom, as the
trace's arithmetic counts them; every other texture's run from the top.
"""
from __future__ import annotations

import weakref
from collections.abc import Hashable
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.backends.common.renderpasses import begin_pass
from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.hiz import level_count
from OpenGLContext.passes.screenspacereflections import DEFAULT_REACH, DEFAULT_THICKNESS, ITERATIONS, NEW_FRAME
from OpenGLContext.passes.device.colorhistory import ColorHistory
from OpenGLContext.passes.device.gbuffertargets import GBufferTextures
from OpenGLContext.passes.device.rayfilter import guide_of
from OpenGLContext.passes.device.rayreflections import RayReflections, TracedFrame, lit_by
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, SAMPLED, ScreenPass
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingLayout, Device, Frame, Pipeline, ShaderStages, Texture, TextureBinding, TextureFormat,
    TextureUsage,
)
from OpenGLContext.render.state import PipelineState
from OpenGLContext.passes.reflectionsettling import ReflectionSettling

__all__ = ['BLOCK_BYTES', 'FILTER', 'FORMATS', 'HiZPair', 'DepthPyramid', 'ScreenReflections', 'block', 'has_pair',
           'hiz_of', 'unsupported_reason']

#: The bytes of the uniform block the draws read: three matrices and five vectors.
BLOCK_BYTES = 3 * 64 + 5 * 16

#: The formats the pass renders to besides the G-buffer's: the pyramid and the kept depth are 32-bit float, the rest
#: 16-bit.
FORMATS = (TextureFormat.R32_FLOAT, TextureFormat.RGBA16_FLOAT)

#: Whether the rays are filtered over their neighbours and accumulated over frames; off, a frame is its rays as they are
#: traced.
FILTER = True

_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST


def unsupported_reason(device: Device) -> Optional[str]:
    """Why ``device`` cannot trace reflections, or None where it can: a format the passes write is not one it renders
    to.
    """
    for format in FORMATS:
        if not device.can_render_to(format):
            return 'the device cannot render to %s' % (format.value,)
    return None


def block(projection: np.ndarray, eye_to_previous: np.ndarray, size: tuple[int, int], traced: tuple[int, int],
          max_roughness: float,
          thickness: float, number: int, reach: float, usable: bool, top_level: int, new_frame: float,
          traced_rays: bool = False,
          filtered: bool = True, checkerboard: bool = False, still: bool = False, anchored: bool = False,
          lobe_weight: float = 1.0) -> bytes:
    """The uniform block of a frame ``size`` pixels across and high whose rays are ``traced`` of it.

    ``projection`` is the row-vector matrix the frame was drawn with, ``eye_to_previous`` takes the eye of this frame to
    the clip of the frame before, ``usable`` says that there is one, ``traced_rays`` that the rays are traced by ray
    query, ``filtered`` that the filter runs over them and ``checkerboard`` that half the pixels trace a frame.
    ``new_frame`` is the weight of this frame's rays against the frames before.  ``still`` says the camera and the ray
    scene are the frame before's (:class:`~OpenGLContext.passes.reflectionsettling.ReflectionSettling`), where the
    filter takes the frame before as it is, and ``anchored`` that the ray scene is and the camera has moved, where it
    keeps the history of a rough surface; otherwise the history is held to the rays about the pixel.  Rays walked on the
    screen weigh ``lobe_weight`` on a rough surface, whose history is kept whatever moved.
    """
    matrix = np.asarray(projection, dtype=np.float64)
    return (framescene.matrix_bytes(framescene.inverse_of(matrix)) + framescene.matrix_bytes(matrix)
            + framescene.matrix_bytes(eye_to_previous) + np.array([
                (max_roughness, thickness, float(number % 64), reach),
                (1.0 / size[0], 1.0 / size[1], 1.0 / traced[0], 1.0 / traced[1]),
                (1.0 if usable else 0.0, float(ITERATIONS), float(top_level), new_frame),
                (1.0 if traced_rays else 0.0, 1.0 if filtered else 0.0, 1.0 if checkerboard else 0.0,
                 1.0 if still else 2.0 if anchored else 0.0),
                (lobe_weight, 0.0, 0.0, 0.0)],
               dtype=np.float32).tobytes())


class DepthPyramid:
    """The nearest-depth pyramid of one view's depth, rebuilt each frame (:class:`~OpenGLContext.passes.hiz.HiZ`).

    The texture is half the depth's size and level 0 is the 2 x 2 minimum of the depth.  A frame whose passes read no
    level above 0 has the one level made (:meth:`build`); the levels above it are made when a pass asks for them
    (:meth:`complete`).
    """

    def __init__(self, device: Device) -> None:
        self._device = device
        self._base = self._pipeline('hiz_base', BindingLayout(0, DEPTH, ShaderStages.FRAGMENT))
        self._reduce = self._pipeline('hiz_reduce', BindingLayout(1, COLOUR, ShaderStages.FRAGMENT))
        self._texture: Optional[Texture] = None
        self._groups: dict[tuple[object, ...], BindGroup] = {}
        #: The levels the last :meth:`build` made.
        self._made = 0

    def _pipeline(self, entry: str, binding: BindingLayout) -> Pipeline:
        return self._device.create_pipeline(pipelines.description(
            PipelineState(), program=slang.module_program(self._device, 'hiz', vertex='screen_vertex', fragment=entry),
            bind_groups=((binding,),), color_format=TextureFormat.R32_FLOAT))

    @property
    def levels(self) -> int:
        """The levels the pyramid has, or 0 before it is built."""
        return self._texture.mip_levels if self._texture is not None else 0

    @property
    def texture(self) -> Optional[Texture]:
        """The pyramid as last built, or None before it is."""
        return self._texture

    def build(self, frame: Frame, depth: Texture, full: bool = True) -> Texture:
        """Record the pyramid of ``depth``, its first level alone where ``full`` is false; the texture, valid until the
        next call.
        """
        size = (max(1, depth.width // 2), max(1, depth.height // 2))
        texture = self._texture
        if texture is None or (texture.width, texture.height) != size:
            texture = self._texture = self._device.create_texture(
                *size, TextureFormat.R32_FLOAT, TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC,
                mip_levels=level_count(depth.width, depth.height))
            self._groups.clear()
        self._made = 0
        self._record(frame, depth, texture, 1 if not full else texture.mip_levels)
        return texture

    def complete(self, frame: Frame, depth: Texture) -> None:
        """Record the levels above those :meth:`build` made of ``depth``'s pyramid, in the frame that built it."""
        texture = self._texture
        if texture is not None:
            self._record(frame, depth, texture, texture.mip_levels)

    def _record(self, frame: Frame, depth: Texture, texture: Texture, until: int) -> None:
        for level in range(self._made, until):
            pipeline = self._base if level == 0 else self._reduce
            key: tuple[object, ...] = (level, depth if level == 0 else None)
            group = self._groups.get(key)
            if group is None:
                binding = TextureBinding(0, depth) if level == 0 else TextureBinding(1, texture, levels=(level - 1, 1))
                group = self._groups[key] = self._device.create_bind_group(pipeline, 0, [binding])
            with begin_pass(frame, texture, None, clear=(1.0, 0.0, 0.0, 1.0), color_level=level) as encoder:
                encoder.set_pipeline(pipeline)
                encoder.set_bind_group(0, group)
                encoder.draw(3)
        self._made = max(self._made, until)

    def release(self) -> None:
        """Give back the pyramid; the next :meth:`build` makes it again."""
        self._texture = None
        self._made = 0
        self._groups.clear()


class HiZPair:
    """The pyramids of the frame's depth and of the frame before's, which every screen-space pass of a device that reads
    one shares.

    The first :meth:`step` of a frame builds the pyramid of its depth; the others of that frame are answered what it
    made.
    """

    def __init__(self, device: Device) -> None:
        self._hizs = (DepthPyramid(device), DepthPyramid(device))
        self._index = 0
        self._frame: Any = _NO_FRAME
        self._depth: Optional[Texture] = None
        self._result: tuple[Texture, Optional[Texture], int] = (cast(Texture, None), None, 0)

    def release(self) -> None:
        """Give back both pyramids; the next :meth:`step` makes them again."""
        for hiz in self._hizs:
            hiz.release()
        self._frame, self._depth = _NO_FRAME, None
        self._result = (cast(Texture, None), None, 0)

    def debug_textures(self) -> dict[str, Texture]:
        """The pyramid of the newest frame, by name, for :mod:`~OpenGLContext.passes.device.debugtargets`; empty before
        one is built.
        """
        texture = self._result[0]
        return {} if texture is None else {'pyramid': texture}

    def step(self, frame: Frame, depth: Texture, full: bool = True) -> tuple[Texture, Optional[Texture], int]:
        """The pyramid of ``depth``, built in ``frame`` where it was not yet, the pyramid of the frame before (None
        where there was none), and the levels of the first.

        A pass that reads no level above the first asks with ``full`` false; the levels are then made for the next that
        asks for them.  The pyramid of the frame before is read at its first level alone.
        """
        if self._frame() is frame and self._depth is depth:
            if full:
                self._hizs[1 - self._index].complete(frame, depth)
            return self._result
        current = self._hizs[self._index]
        pyramid = current.build(frame, depth, full)
        self._result = (pyramid, self._hizs[1 - self._index].texture, current.levels)
        self._index = 1 - self._index
        self._frame, self._depth = weakref.ref(frame), depth
        return self._result


def _NO_FRAME() -> None:
    """The frame of a pair that has built none."""
    return None


def has_pair(device: Device) -> bool:
    """Whether ``device`` has had its pyramids made."""
    return device.has_kept(HiZPair)


def hiz_of(device: Device) -> HiZPair:
    """The pyramids ``device``'s screen-space passes share, kept by the device until it closes
    (:meth:`~OpenGLContext.render.device.Device.kept`).
    """
    return device.kept(HiZPair, lambda: HiZPair(device))


class ScreenReflections:
    """The trace, the filter and the correction of one view's frames."""

    def __init__(self, device: Device, history: Optional[ColorHistory] = None) -> None:
        self._device = device
        #: The frame before; shared with the other passes that read it where the pass gives one.
        self.history = history if history is not None else ColorHistory(device)
        self._owns_history = history is None
        #: The pyramid of this frame and of the frame before: the second is what a hit is checked against.
        self._hiz = hiz_of(device)
        rgba = TextureFormat.RGBA16_FLOAT
        self._trace = ScreenPass(device, 'ssr_trace', 'trace_fragment', (rgba,),
                                 (DEPTH, COLOUR, COLOUR, COLOUR, SAMPLED, COLOUR), BLOCK_BYTES, filter='linear')
        self._resolve = ScreenPass(device, 'ssr_resolve', 'resolve_fragment', (rgba,),
                                   (COLOUR, COLOUR, COLOUR, SAMPLED, COLOUR), BLOCK_BYTES, filter='linear')
        self._apply = ScreenPass(device, 'ssr_apply', 'apply_fragment', (rgba, rgba),
                                 (COLOUR, COLOUR, COLOUR, COLOUR, COLOUR, DEPTH, COLOUR), BLOCK_BYTES)
        #: The rays traced by ray query, made when a frame first asks for them.
        self._rays: Optional[RayReflections] = None
        self._size: Optional[tuple[int, int]] = None
        self._textures: dict[str, Texture] = {}
        #: Which of the two filtered textures the next resolve writes, the other being the one before.
        self._write = 0
        self._settling = ReflectionSettling()

    @property
    def converging(self) -> int:
        """The frames a view that stays as it is still wants for the reflections' grain to average out."""
        return self._settling.wanted

    def _fit(self, size: tuple[int, int]) -> None:
        if self._size == size:
            return
        if self._size is not None:
            # a resize: what was kept is of another size's frame
            self.history.reset()
        width, height = size
        half = (max(1, (width + 1) // 2), max(1, (height + 1) // 2))
        sizes = {'traced': half, 'filtered0': half, 'filtered1': half}
        # where the device traces rays, the trace is written by a compute pass (rayreflections)
        written = TextureUsage.STORAGE if self._device.ray_queries else TextureUsage(0)
        self._textures = {name: self._device.create_texture(*extent, TextureFormat.RGBA16_FLOAT,
                                                            _USAGE | (written if name == 'traced' else TextureUsage(0)))
                          for name, extent in sizes.items()}
        for each in (self._trace, self._resolve, self._apply, self._rays):
            if each is not None:
                each.release()
        self._size = size
        self._write = 0
        self._settling.reset()

    def _corrected_textures(self, size: tuple[int, int]) -> tuple[Texture, Texture]:
        """The corrected colour and the specular light left, made when a frame first applies the reflections by
        themselves and again where the size changes.
        """
        held = self._textures.get('corrected')
        if held is None or (held.width, held.height) != tuple(size):
            for name in ('corrected', 'specular'):
                self._textures[name] = self._device.create_texture(*size, TextureFormat.RGBA16_FLOAT, _USAGE)
        return self._textures['corrected'], self._textures['specular']

    def trace(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray, max_roughness: float, thickness: float = DEFAULT_THICKNESS,
              reach: float = DEFAULT_REACH,
              number: int = 0, traced_frame: Optional[TracedFrame] = None, share: int = 1,
              unjittered: Optional[np.ndarray] = None) -> tuple[Texture, bytes]:
        """Record the rays and the filter of the reflections: the filtered rays, at half the frame's size, and the
        uniform block they were made with.

        ``projection`` is what the frame was drawn with and ``model_view`` the camera's world-to-eye matrix, in the
        row-vector convention, without jitter. ``traced_frame`` is what the rays are traced with by ray query, None for
        a walk through the depth pyramid; with ``share`` 2 half the pixels trace by ray query a frame, in a checkerboard
        the filter fills. ``unjittered`` is the projection without the frame's jitter, by which a still view is told
        from one that moves (:class:`~OpenGLContext.passes.reflectionsettling.ReflectionSettling`); without it
        ``projection`` is. The texture answered is valid until the next call, which the correction (:meth:`apply`, or
        the one of :class:`~OpenGLContext.passes.device.screencorrections.ScreenCorrections`) reads.
        """
        size = gbuffer.size
        self._fit(size)
        pyramid, earlier, levels = self._hiz.step(frame, depth, traced_frame is None)
        found = self.history.eye_to_previous(model_view)
        usable = found is not None and self.history.texture is not None
        traced = self._textures['traced']
        previous = self._textures['filtered%d' % (1 - self._write)]
        written = self._textures['filtered%d' % self._write]
        checkerboard = traced_frame is not None and FILTER and share >= 2
        camera = np.asarray(model_view, dtype=np.float64) @ np.asarray(unjittered if unjittered is not None
                                                                       else projection, dtype=np.float64)
        weight = self._settling.frame(camera, lit_by(traced_frame) if traced_frame is not None else None)
        packed = block(projection, found if found is not None else np.identity(4), size, (traced.width, traced.height),
                       max_roughness,
                       thickness, number, reach, usable, levels, weight, traced_frame is not None, FILTER, checkerboard,
                       self._settling.still,
                       self._settling.anchored, self._settling.lobe_weight)
        # With no frame before, the trace stops at its first test and reads neither history texture.
        history = self.history.texture if usable and self.history.texture is not None else scene
        history_depth = earlier if usable and earlier is not None else pyramid
        if traced_frame is None:
            self._trace.run(frame, (traced,), packed,
                            (depth, gbuffer.normal, gbuffer.surface, pyramid, history, history_depth), clear=(0.0,) * 4)
        else:
            if self._rays is None:
                self._rays = RayReflections(self._device, BLOCK_BYTES)
            self._rays.run(frame, traced, packed, (depth, gbuffer.normal, gbuffer.surface, history, history_depth),
                           model_view, projection, traced_frame, 2 if checkerboard else 1)
        drawn = guide_of(self._device, gbuffer)
        guides = drawn.run(frame, depth, gbuffer, projection)
        before = drawn.previous.shading if drawn.previous is not None else guides.shading
        self._resolve.run(frame, (written,), packed, (guides.shading, guides.surface, traced, previous, before),
                          clear=(0.0,) * 4)
        self._write = 1 - self._write
        return written, packed

    def apply(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray, max_roughness: float, thickness: float = DEFAULT_THICKNESS,
              reach: float = DEFAULT_REACH,
              number: int = 0, ambient_specular: Optional[Texture] = None,
              traced_frame: Optional[TracedFrame] = None, share: int = 1,
              unjittered: Optional[np.ndarray] = None) -> tuple[Texture, Texture]:
        """Record the reflections: ``scene`` with them traced, and the image-based specular light they leave uncovered.

        The arguments are :meth:`trace`'s, and ``ambient_specular`` the image-based specular light to scale where it is
        not the G-buffer's. Both textures answered are valid until the next call.
        """
        written, packed = self.trace(frame, scene, depth, gbuffer, projection, model_view, max_roughness, thickness,
                                     reach, number, traced_frame, share,
                                   unjittered)
        return self.correct(frame, scene, depth, gbuffer, written, packed, ambient_specular)

    def correct(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, written: Texture,
                packed: bytes,
                ambient_specular: Optional[Texture] = None) -> tuple[Texture, Texture]:
        """Record the draw that applies the filtered rays ``written`` and the block ``packed`` that :meth:`trace`
        answered to ``scene``.

        Answers the corrected colour and the specular light left uncovered, valid until the next call.
        """
        probe = ambient_specular if ambient_specular is not None else gbuffer.ambient_specular
        corrected, specular = self._corrected_textures(gbuffer.size)
        self._apply.run(frame, (corrected, specular), packed,
                        (scene, gbuffer.surface, probe, gbuffer.specular_weight, written, depth, gbuffer.normal),
                        clear=(0.0,) * 4)
        return corrected, specular

    def debug_textures(self) -> dict[str, Texture]:
        """The trace, the filtered result and the corrected colour by name, for
        :mod:`~OpenGLContext.passes.device.debugtargets`.
        """
        if not self._textures:
            return {}
        return {name: self._textures[key] for name, key in (
            ('traced', 'traced'), ('filtered', 'filtered%d' % (1 - self._write)), ('corrected', 'corrected'),
            ('specular', 'specular'))
            if key in self._textures}

    def remember(self, frame: Frame, shown: Texture, model_projection: np.ndarray) -> None:
        """Record the copy of ``shown``, the finished colour of the frame, for the next frame's rays to read.

        The frame's depth is kept as its pyramid, which :meth:`apply` has built and keeps beside the next frame's.
        """
        self.history.remember(frame, shown, model_projection)

    def release(self) -> None:
        """Give back the targets; the next call makes them again, and the history too where this pass made it."""
        if self._owns_history:
            self.history.release()
        for each in (self._trace, self._resolve, self._apply):
            each.release()
        self._rays = None
        self._textures = {}
        self._size = None
        self._settling.reset()
