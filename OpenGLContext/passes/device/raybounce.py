"""Diffuse global illumination traced by ray query for the raster pass, on a device with ray queries and a table of
textures.

:class:`RayBounce` is :class:`~OpenGLContext.passes.device.screenbounce.ScreenBounce` where the bounce light is traced
(``gi.method='rays'``).  The passes, on the G-buffer of :mod:`OpenGLContext.passes.device.gbuffertargets` and the colour
of the frame before (:class:`~OpenGLContext.passes.device.colorhistory.ColorHistory`):

1. ``shaders/slang/rt_gi_links.slang`` marks which probes of the irradiance cache (below) can see their neighbours along
   each axis, for the lookups of the cache that follow.
2. ``shaders/slang/rt_gi.slang`` updates the cache, a thread a texel of it, and traces rays over the cosine-weighted
   hemisphere of each pixel of a target half the frame's size, half of its pixels each frame, in a checkerboard whose
   traced pixels are written side by side into a target half as wide and then put in their places.  A ray is traced
   against the frame's :class:`~OpenGLContext.passes.device.rayrecords.FrameRays`, and a hit that was not on the screen
   is shaded where it is met, its further bounces read from the cache.  A pixel more than ``far`` metres from the eye
   takes the cache's light where it is and sends no ray.  A ray that finds nothing within the range brings the
   environment: a pixel is lit by the environment's irradiance on its surface times the share of the environment's
   radiance, weighted by direction, that the rays that left carry, so that a surface nothing covers has the light the
   lit colour's own environment term gives it, and one that is covered has less.
3. A :class:`~OpenGLContext.passes.device.rayfilter.RayFilter` (``shaders/slang/rt_gi_resolve.slang``) filters the rays
   over their neighbours and accumulates them over frames.
4. ``shaders/slang/ssgi_apply.slang`` takes the image-based diffuse light out of the lit colour and puts the surface's
   diffuse colour times the accumulated light in its place, upsampled to the frame's size.  What it leaves of the
   image-based light, for ambient occlusion to scale, is that of a pixel nothing was traced for.

A pixel no lit draw wrote (surface class 0) or that is a mirror (class 5) is left as it was.  It names no graphics API.
"""
from __future__ import annotations

from collections.abc import Hashable
from typing import Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.screenspacegi import DEFAULT_RADIUS
from OpenGLContext.passes.screenspacereflections import DEFAULT_THICKNESS, NEW_FRAME
from OpenGLContext.passes.device.colorhistory import ColorHistory
from OpenGLContext.passes.device.gbuffertargets import GBufferTextures
from OpenGLContext.passes.device.screenbounce import BLOCK_BYTES as APPLY_BYTES
from OpenGLContext.passes.device.screenbounce import block as apply_block
from OpenGLContext.passes.device.rayfilter import RayFilter, RayGuide, guide_of
from OpenGLContext.passes.device.screenreflections import BLOCK_BYTES, hiz_of
from OpenGLContext.passes.device.screenreflections import block as trace_block
from OpenGLContext.passes.device.rayreflections import (
    GI_VIEW_BYTES, LAYOUT, VIEW_BYTES, HeldCache, TracedFrame, hit_bindings, lit_by, view_block,
)
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, SAMPLED, ComputeScreenPass, ScreenPass
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, ShaderStages, Texture,
    TextureFormat, TextureUsage,
)

__all__ = ['cache_window', 'BOUNCE_FRAMES', 'BounceSettling', 'CACHE_BLEND', 'CACHE_CELLS', 'CACHE_STRIDE',
           'SETTLED_BLEND', 'SETTLE_AFTER', 'cache_blend', 'cache_stride', 'DEFAULT_CELL', 'DEFAULT_FAR',
           'DEFAULT_RANGE', 'FRAME_CYCLE', 'first_ray', 'GI_BYTES', 'LINKS_BLOCK_BYTES', 'LINKS_FRAMES', 'MARK_CYCLE',
           'MAX_RAYS', 'SPARE_STRIDE', 'USE_FRAMES', 'STRIDES', 'WINDOW_AHEAD', 'RayBounce', 'gi_block']

#: How far a ray goes before it takes the environment's light, in metres, where the definition names none.
DEFAULT_RANGE = 30.0
#: The most rays a pixel of the half-size target traces.
MAX_RAYS = 16
#: The frames after which a pixel's rays come round to the directions they started with.  A still view averages the
#: light of some hundred frames, and what error its rays leave is a fixed pattern on a flat wall, the smaller the more
#: directions went into it.
FRAME_CYCLE = 1024
#: The pixels between the neighbours each draw of the filter takes.  Each is odd, so that a pixel the checkerboard left
#: out finds traced ones; the last draw takes its neighbours only for pixels of few frames (rt_gi_resolve.slang).
STRIDES = (1, 3, 7)
#: The cells of the irradiance cache each way (x, y, z), and the least weight a new sample of a probe has: the first
#: frames of a cache are averaged evenly, so that the light of the bounces that build up over frames is there within a
#: few of them.
CACHE_CELLS = (32, 16, 32)
CACHE_BLEND = 0.1
#: Once the light of the bounces has gathered, one frame in this many updates each probe of the cache: the probes are in
#: groups, and the frames take the groups in turn. A probe new to the window is written in the frame it enters.
CACHE_STRIDE = 4
#: While the light of the bounces gathers, as it does for as long as the scene moves, the frames between the updates of
#: a probe that no lookup of a pixel's rays or of a reflection's has read in the last :data:`USE_FRAMES` frames.  Such a
#: probe gives its light to the probes that are read.
SPARE_STRIDE = 4
USE_FRAMES = 8
#: What the number of a frame wraps at in the marks of the probes read, which 32-bit floats hold exactly.
MARK_CYCLE = 1 << 20
#: The least weight a new sample of a probe has while the cache's window and the light it gathers stay as they are, and
#: the frames of such a stillness after which the samples go on being averaged evenly down to it: by then the first
#: bounces have reached the cache.
SETTLED_BLEND = 1.0 / 256.0
SETTLE_AFTER = 40
#: How far ahead of the eye the centre of the cache's window is, as a share of the window's extent along each axis.
WINDOW_AHEAD = 0.3
#: The frames after the ray scene last changed that the light of the bounces takes to gather: each bounce reads the
#: frame and the cache of the frame before it, so the light builds up over frames, and a scene of albedo 0.5 has 0.9 to
#: 1.0 of the light it settles to after this many.
BOUNCE_FRAMES = 400
#: The distance in metres from the eye beyond which a pixel takes the light of the cache in place of rays, where the
#: definition names none.
DEFAULT_FAR = 6.0
#: The side of a cell of the cache in metres, where the definition names none.
DEFAULT_CELL = 1.0
#: The bytes of the ``GiView`` block: six vectors.
GI_BYTES = GI_VIEW_BYTES
#: The bytes of the block the links pass is given, which it does not read.
LINKS_BLOCK_BYTES = 16
#: The frames the links are made again for after the scene changes.
LINKS_FRAMES = 3

_GI_LAYOUT = (*LAYOUT, BindingLayout(len(LAYOUT), BindingKind.UNIFORM, ShaderStages.FRAGMENT))
_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
#: The textures the compute passes write: the rays, and the cache and its lights and links.
_TRACED_USAGE = TextureUsage.STORAGE | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST


def cache_blend(age: int, still: int) -> float:
    """The weight of a new sample of a probe whose cache has the ``age`` frames before it, of which the last ``still``
    had its window and its light.

    The first frames are averaged evenly, later ones weigh :data:`CACHE_BLEND`; past :data:`SETTLE_AFTER` still frames
    they go on being averaged evenly, down to :data:`SETTLED_BLEND`.
    """
    settled = max(SETTLED_BLEND, 1.0 / (still - SETTLE_AFTER + 1)) if still > SETTLE_AFTER else CACHE_BLEND
    return max(min(CACHE_BLEND, settled), 1.0 / (age + 1))


def cache_stride(wanted: int, readable: bool) -> int:
    """The frames between one probe's updates of the cache: :data:`CACHE_STRIDE` where the cache can be read and the
    light of the bounces has gathered (``wanted``, from :class:`BounceSettling`, is 0), 1 while it is still
    gathering."""
    return CACHE_STRIDE if readable and wanted <= 0 else 1


def first_ray(number: int, rays: int) -> int:
    """The number, along a pixel's sequence of directions, of the first of the ``rays`` it sends in frame ``number``.

    The numbers of one frame follow those of the frame before, so that no two frames of a :data:`FRAME_CYCLE` send the
    same one.
    """
    return (number % FRAME_CYCLE) * rays


def gi_block(rays: int, intensity: float, cell: float = DEFAULT_CELL, window: Optional[np.ndarray] = None,
             before: Optional[np.ndarray] = None, blend: float = CACHE_BLEND, lamps: float = 0.0, reference: int = 0,
             far: float = 0.0, stride: int = 1, phase: int = 0, first: int = 0, number: int = 0,
             spares: bool = False) -> bytes:
    """The ``GiView`` block: ``rays`` a traced pixel (1 to :data:`MAX_RAYS`), the ``intensity`` of what they gather and
    the ``cell`` of the cache.

    ``window`` is the first cell of the cache's window, ``before`` the first cell of the window a frame ago where the
    cache of that frame can be read and None where it cannot, ``blend`` the weight of a new sample of a probe and
    ``lamps`` the emissive channel, in linear radiance, from which a shape's lamps (``lights.emissive``) give its light,
    0 where there are none: the emission of a surface that reaches it is not counted as light for a hit, and the frame's
    colour is not read for that hit either, since it holds the emission.  ``far`` is the distance in metres beyond which
    a pixel takes the light of the cache in place of rays, 0 for none.  With a ``stride`` above 1 a probe already in the
    window is updated by the frames whose ``phase`` (a frame's number modulo the stride) is that of its group of rows of
    the atlas, and keeps what it held in the others. ``first`` is the number of the first ray a pixel sends this frame
    (:func:`first_ray`), ``number`` the frame's, which marks the probes its lookups read, and ``spares`` whether the
    probes no lookup has marked lately are updated one frame in :data:`SPARE_STRIDE`.
    """
    stride = max(int(stride), 1)
    low = np.zeros(3) if window is None else np.asarray(window, dtype=np.float64)
    last = np.zeros(3) if before is None else np.asarray(before, dtype=np.float64)
    return np.array([
        (min(max(int(rays), 1), MAX_RAYS), intensity, cell, max(float(lamps), 0.0)),
        (*low, 0.0 if before is None else 1.0),
        (*last, blend),
        (*CACHE_CELLS, float(int(reference))),
        (max(float(far), 0.0), float(stride), float(int(phase) % stride), float(first)),
        (float(number % MARK_CYCLE), float(USE_FRAMES if spares and stride == 1 else 0), float(SPARE_STRIDE),
         float(MARK_CYCLE))], np.float32).tobytes()


def cache_window(model_view: np.ndarray, cell: float) -> np.ndarray:
    """The first cell of the cache's window for a camera with the row-vector world-to-eye matrix ``model_view``.

    The window's centre is :data:`WINDOW_AHEAD` of its extent on each axis ahead of the eye along the way it looks, so
    that it holds more of what is seen than of what is behind, and the eye is inside it.
    """
    to_world = framescene.inverse_of(np.asarray(model_view, dtype=np.float64))
    forward = -to_world[2, :3] / max(float(np.linalg.norm(to_world[2, :3])), 1e-12)
    extent = np.array(CACHE_CELLS, dtype=np.float64) * cell
    centre = to_world[3, :3] + WINDOW_AHEAD * extent * forward
    first: np.ndarray = np.floor(centre / cell) - np.array(CACHE_CELLS) // 2
    return first


class BounceSettling:
    """The frames the light of the bounces still wants after the ray scene changed.

    The count restarts where the scene's :attr:`~OpenGLContext.render.rays.RayScene.version` is not the one the frame
    before saw, and where the cache has no frame before it (the first frame, a frame drawn while the scene was being
    built, another cell size).
    """

    def __init__(self, frames: int = BOUNCE_FRAMES) -> None:
        self.frames = frames
        self._version: Optional[int] = None
        self._still = 0

    def frame(self, version: int, readable: bool = True) -> None:
        """Count a frame drawn against the ray scene at ``version``, whose cache ``readable`` says holds the frame
        before's.
        """
        self._still = self._still + 1 if readable and version == self._version else 0
        self._version = version

    def reset(self) -> None:
        """Forget what was counted, as releasing the pass does."""
        self._version, self._still = None, 0

    @property
    def wanted(self) -> int:
        """The frames still wanted for the light of the bounces to gather."""
        return max(0, self.frames - self._still)


class RayBounce:
    """The rays, the filter and the correction of one view's frames."""

    #: Whether the pixels the checkerboard traces in a frame are written side by side into a target half as wide and
    #: then put in their places, so that every lane of a wave traces, or the half-size target is dispatched whole with
    #: half its pixels tracing.  The samples are the same.
    COMPACT = True
    #: Whether the probes of the cache that nothing on the screen reads are updated one frame in :data:`SPARE_STRIDE`,
    #: or each as often as the rest.
    SPARE = True

    def __init__(self, device: Device, history: ColorHistory) -> None:
        self._device = device
        self.history = history
        #: The pyramid of this frame and of the frame before: the second is what a hit is checked against.
        self._hiz = hiz_of(device)
        rgba = TextureFormat.RGBA16_FLOAT
        inputs = (DEPTH, COLOUR, COLOUR, COLOUR, SAMPLED, COLOUR, COLOUR, COLOUR, COLOUR, COLOUR)
        #: The reference trace traces every pixel of the half-size target; the checkerboard's pixels are traced side by
        #: side and put in place. The entries that look the cache up for a pixel write the marks of the probes they read
        #: beside the light, and the cache's reads them.
        def traced_by(entry: str, outputs: int = 1) -> ComputeScreenPass:
            return ComputeScreenPass(device, 'rt_gi', entry, outputs, inputs, BLOCK_BYTES, filter='linear',
                                     further=_GI_LAYOUT)

        self._trace = traced_by('trace_compute', 2)
        self._compact = traced_by('compact_trace_compute', 2)
        self._expand = traced_by('expand_compute', 2)
        self._cache_pass = traced_by('cache_compute', 2)
        self._lights_pass = traced_by('lights_compute')
        self._links_pass = ComputeScreenPass(device, 'rt_gi_links', 'links_compute', 1, (), LINKS_BLOCK_BYTES,
                                             further=_GI_LAYOUT)
        self._filter = RayFilter(device, 'rt_gi_resolve', STRIDES, guided=True)
        self._apply = ScreenPass(device, 'ssgi_apply', 'apply_fragment', (rgba, rgba, rgba),
                                 (COLOUR, DEPTH, COLOUR, COLOUR, COLOUR, COLOUR, COLOUR, COLOUR), APPLY_BYTES)
        self._camera = device.create_buffer(BufferUsage.UNIFORM, VIEW_BYTES)
        self._frame = device.create_buffer(BufferUsage.UNIFORM, framescene.FRAME_BYTES)
        self._gi: Buffer = device.create_buffer(BufferUsage.UNIFORM, GI_BYTES)
        self._sampler = device.create_sampler(filter='linear', wrap='repeat')
        self._group: Optional[tuple[tuple[object, ...], BindGroup]] = None
        self._size: Optional[tuple[int, int]] = None
        self._textures: dict[str, Texture] = {}
        self._empty: Optional[Texture] = None
        #: The guides of the last view drawn, which :meth:`debug_textures` reads the shading guide of.
        self._guides: Optional[RayGuide] = None
        #: The cache's atlas of this frame and of the frame before, the first cell of the window the last frame wrote,
        #: and the cell's side.
        self._atlas: list[Texture] = []
        self._links: Optional[Texture] = None
        self._light_cells: Optional[Texture] = None
        #: The number of the frame that last looked up the eight probes from each, for the pixels and the reflections.
        self._marks: Optional[Texture] = None
        self._atlas_write = 0
        self._window: Optional[np.ndarray] = None
        self._cell: Optional[float] = None
        #: The frames the cache has been written, which set how much a new sample weighs.
        self._cache_age = self._cache_still = 0
        self._cache_stays: Optional[tuple[bytes, Hashable]] = None
        #: The ``GiView`` block the last frame wrote the cache with.
        self._block: Optional[bytes] = None
        self._cache_group: Optional[tuple[tuple[object, ...], BindGroup]] = None
        #: The scene the links were last made for.
        self._links_serial = -1
        self._links_frames = 0
        self._links_group: Optional[tuple[tuple[object, ...], BindGroup]] = None
        self._settling = BounceSettling()
        #: The path length of the reference trace the last frame was drawn with, which has no cache and so no bounces to
        #: wait for.
        self._reference = 0
        self._lights_group: Optional[tuple[tuple[object, ...], BindGroup]] = None
        self._compact_group: Optional[tuple[tuple[object, ...], BindGroup]] = None
        self._expand_group: Optional[tuple[tuple[object, ...], BindGroup]] = None

    @property
    def converging(self) -> int:
        """The frames a view that stays as it is still wants for the rays' grain to settle and the light of the bounces
        to gather.
        """
        return max(self._filter.converging, 0 if self._reference else self._settling.wanted)

    def _fit(self, size: tuple[int, int]) -> None:
        if self._size == size:
            return
        width, height = size
        half = (max(1, (width + 1) // 2), max(1, (height + 1) // 2))
        sizes = {'traced': half, 'compact': ((half[0] + 1) // 2, half[1])}
        self._textures = {name: self._device.create_texture(*extent, TextureFormat.RGBA16_FLOAT,
                                                            _TRACED_USAGE if name in ('traced', 'compact') else _USAGE)
                          for name, extent in sizes.items()}
        #: Rays that found nothing, the size of the traced ones, which the filter is given in frames that trace none.
        self._empty = self._device.create_texture(*half, TextureFormat.RGBA16_FLOAT, _USAGE)
        self._empty.write(np.zeros((half[1], half[0], 4), np.float16))
        for each in (self._trace, self._compact, self._expand, self._apply):
            each.release()
        self._group = None
        self._size = size

    def _atlases(self) -> None:
        """Make the two atlases of the cache: a texel for each face of each probe, the probes of a row of the window
        side by side.
        """
        if not self._atlas:
            nx, ny, nz = CACHE_CELLS
            self._atlas = [self._device.create_texture(6 * nx, nz * ny, TextureFormat.RGBA16_FLOAT, _TRACED_USAGE)
                           for _ in range(2)]
            self._links = self._device.create_texture(6 * nx, nz * ny, TextureFormat.R8_UNORM, _TRACED_USAGE)
            self._light_cells = self._device.create_texture(nx, nz * ny, TextureFormat.RGBA16_FLOAT, _TRACED_USAGE)
            self._marks = self._device.create_texture(nx, nz * ny, TextureFormat.R32_FLOAT, _TRACED_USAGE)
            self._marks.write(np.zeros((nz * ny, nx), np.float32))
            self._lights_pass.release()
            self._cache_pass.release()
            self._links_pass.release()
            self._cache_group = None
            self._window = self._cell = None
            self._cache_age = self._cache_still = 0
            self._cache_stays = None

    def apply(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray, unjittered: np.ndarray, traced: TracedFrame, complete: bool = True, rays: int = 1,
              reach: float = DEFAULT_RANGE,
              intensity: float = 1.0, number: int = 0, ambient_diffuse: Optional[Texture] = None,
              cell: float = DEFAULT_CELL, lamps: float = 0.0, reference: int = 0, far: float = DEFAULT_FAR,
              ambient_specular: Optional[Texture] = None) -> tuple[Texture, Texture, Texture]:
        """Record the bounce light: ``scene`` with it traced, and the image-based diffuse and specular light it leaves
        uncovered.

        This is :meth:`trace`, whose arguments these are, and :meth:`correct` after it.
        """
        found = self.trace(frame, scene, depth, gbuffer, projection, model_view, unjittered, traced, complete, rays,
                           reach, intensity, number,
                           cell, lamps, reference, far)
        return self.correct(frame, scene, depth, gbuffer, projection, found, number, ambient_diffuse, ambient_specular)

    def correct(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
                found: Texture,
                number: int = 0, ambient_diffuse: Optional[Texture] = None,
                ambient_specular: Optional[Texture] = None) -> tuple[Texture, Texture, Texture]:
        """Record the light ``found`` by :meth:`trace` applied to ``scene``, and the image-based diffuse and specular
        light it leaves uncovered.

        ``ambient_diffuse`` is the diffuse light to replace where it is not the G-buffer's, and ``ambient_specular`` the
        specular light the reflections left where it is not the G-buffer's: it is scaled by the traced diffuse light
        over the environment's, since the walls that keep the environment's diffuse light from a surface keep its
        reflection of the sky from it too.  The textures answered are valid until the next call.
        """
        size = gbuffer.size
        targets = tuple(self._textures.get(name) or self._full(name, size)
                        for name in ('corrected', 'diffuse', 'specular'))
        probe = ambient_diffuse if ambient_diffuse is not None else gbuffer.ambient_diffuse
        reflected = ambient_specular if ambient_specular is not None else gbuffer.ambient_specular
        covered = apply_block(projection, np.identity(4), size, (found.width, found.height), DEFAULT_RADIUS, number,
                              False, True)
        self._apply.run(frame, targets, covered,
                        (scene, depth, gbuffer.normal, gbuffer.surface, probe, gbuffer.diffuse_colour, found,
                         reflected), clear=(0.0,) * 4)
        return targets[0], targets[1], targets[2]

    def _full(self, name: str, size: tuple[int, int]) -> Texture:
        """The target ``name`` of the frame's size, which a frame that applies the light with the reflections and the
        occlusion has none of.
        """
        made = self._textures[name] = self._device.create_texture(*size, TextureFormat.RGBA16_FLOAT, _USAGE)
        return made

    def trace(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray, unjittered: np.ndarray, traced: TracedFrame, complete: bool = True, rays: int = 1,
              reach: float = DEFAULT_RANGE,
              intensity: float = 1.0, number: int = 0, cell: float = DEFAULT_CELL, lamps: float = 0.0,
              reference: int = 0,
              far: float = DEFAULT_FAR) -> Texture:
        """Record the rays and their filter: the light that reaches each pixel, at half the frame's size, valid until
        the next call.

        ``projection`` is what the frame was drawn with and ``model_view`` and ``unjittered`` the camera's world-to-eye
        and projection matrices, in the row-vector convention, without jitter.  ``traced`` is what the rays are traced
        with and ``complete`` whether the ray scene holds everything the frame places: while it does not, what a hit is
        lit by is wrong (a light's shadow rays pass through what is yet to be built), so nothing is traced and the frame
        is lit by the history the filter holds.  ``rays`` is the number a traced pixel sends, ``reach`` how far in
        metres a ray looks for a surface, ``intensity`` multiplies the light they gather, ``cell`` is the side in metres
        of a cell of the cache of the light that reaches the surfaces they hit, ``lamps`` the emissive channel from
        which a shape's emission is no light for a hit (:func:`gi_block`), ``reference`` the path length of the
        reference trace in place of the cache, and ``far`` the distance in metres beyond which a pixel takes the cache's
        light and sends no ray. ``scene`` is the frame's lit colour, bound where there is no frame before to read.
        """
        size = gbuffer.size
        self._fit(size)
        if not complete:
            return self._held(frame, depth, gbuffer, projection, model_view, unjittered, traced)
        self._atlases()
        # The rays read the depth of the frame before at the first level of its pyramid and no level of this frame's
        # above it.
        pyramid, earlier, levels = self._hiz.step(frame, depth, full=False)
        found = self.history.eye_to_previous(model_view)
        usable = found is not None and self.history.texture is not None
        target = self._textures['traced']
        previous_colour = self.history.texture if usable and self.history.texture is not None else scene
        previous_depth = earlier if usable and earlier is not None else pyramid
        packed = trace_block(projection, found if found is not None else np.identity(4), size,
                             (target.width, target.height), 1.0,
                             DEFAULT_THICKNESS, number, reach, usable, levels, NEW_FRAME, True)
        self._camera.write(view_block(model_view, projection, target.height, traced.casting, traced.seed))
        self._frame.write(traced.frame_block)
        window = cache_window(model_view, cell)
        readable = self._window is not None and self._cell == cell
        self._cache_age = self._cache_age + 1 if readable else 0
        lights = lit_by(traced, framescene.inverse_of(model_view))
        stays = (window.tobytes(), lights)
        self._cache_still = self._cache_still + 1 if readable and stays == self._cache_stays else 0
        self._cache_stays = stays
        self._settling.frame(traced.rays.version, readable)
        self._reference = reference
        blend = cache_blend(self._cache_age, self._cache_still)
        stride = cache_stride(self._settling.wanted, readable)
        self._block = gi_block(rays, intensity, cell, window, self._window if readable else None, lamps=lamps,
                               reference=reference, blend=blend,
                               far=far, stride=stride, phase=number % stride,
                               first=first_ray(number, min(max(rays, 1), MAX_RAYS)),
                               number=number, spares=self.SPARE and self._cache_age >= USE_FRAMES)
        self._gi.write(self._block)
        key = (traced.rays.serial, traced.irradiance, traced.prefilter, traced.environment_sampler, traced.zones,
               traced.lights)
        if self._group is None or self._group[0] != key:
            entries = [*hit_bindings(traced, self._camera, self._frame, self._sampler),
                       BufferBinding(len(LAYOUT), self._gi, size=GI_BYTES)]
            self._group = (key, self._trace.group(entries))
            self._compact_group = (key, self._compact.group(entries))
            self._expand_group = (key, self._expand.group(entries))
            self._cache_group = (key, self._cache_pass.group(entries))
            self._links_group = (key, self._links_pass.group(entries))
            self._lights_group = (key, self._lights_pass.group(entries))
        assert self._cache_group is not None
        before, written = self._atlas[1 - self._atlas_write], self._atlas[self._atlas_write]
        assert self._links is not None and self._links_group is not None and self._marks is not None
        # What each probe sees of its neighbours changes with the scene, which a frame traces against a frame after it
        # changes, and with the cells the window takes in.
        if not readable or traced.rays.serial != self._links_serial:
            self._links_serial, self._links_frames = traced.rays.serial, LINKS_FRAMES
        assert self._light_cells is not None and self._lights_group is not None and self._empty is not None
        if self._window is None or not np.array_equal(window, self._window) or self._links_frames > 0:
            self._links_pass.run(frame, (self._links,), bytes(LINKS_BLOCK_BYTES), (), further=self._links_group[1])
        self._links_frames = max(self._links_frames - 1, 0)
        common = (depth, gbuffer.normal, gbuffer.surface, pyramid, previous_colour, previous_depth)
        # Which of the frame's lights count in each cell, for the lights the hits are lit by.
        self._lights_pass.run(frame, (self._light_cells,), packed,
                              (*common, before, self._links, self._links, self._empty),
                              further=self._lights_group[1])
        self._cache_pass.run(frame, (written, self._marks), packed,
                             (*common, before, self._links, self._light_cells, self._empty),
                             further=self._cache_group[1])
        lit = (*common, written, self._links, self._light_cells)
        if reference or not self.COMPACT:
            self._trace.run(frame, (target, self._marks), packed, (*lit, self._empty), further=self._group[1])
        else:
            assert self._compact_group is not None and self._expand_group is not None
            compact = self._textures['compact']
            self._compact.run(frame, (compact, self._marks), packed, (*lit, self._empty),
                              further=self._compact_group[1])
            self._expand.run(frame, (target, self._marks), packed, (*lit, compact), further=self._expand_group[1])
        self._window, self._cell = window, cell
        self._atlas_write = 1 - self._atlas_write
        guides = self._guides = guide_of(self._device, gbuffer)
        guide = guides.run(frame, depth, gbuffer, projection).shading
        return self._filter.run(frame, depth, gbuffer, target, projection, model_view, unjittered, lights, guide=guide,
                                previous_guide=guides.previous.shading if guides.previous is not None else None)

    def _held(self, frame: Frame, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray,
              unjittered: np.ndarray, traced: TracedFrame) -> Texture:
        """The frame while the ray scene is incomplete: nothing is traced, what a hit is lit by would be wrong, and the
        light is what the frames before gathered.

        The filter reprojects its history over rays that found nothing, the cache is left as it is, and the frame is not
        counted toward the settling of the bounce light.
        """
        assert self._empty is not None
        guides = self._guides = guide_of(self._device, gbuffer)
        guide = guides.run(frame, depth, gbuffer, projection).shading
        return self._filter.run(frame, depth, gbuffer, self._empty, projection, model_view, unjittered,
                                lit_by(traced, framescene.inverse_of(model_view)), guide=guide,
                                previous_guide=guides.previous.shading if guides.previous is not None else None)

    def held_cache(self) -> Optional[HeldCache]:
        """The cache the last frame wrote and the block that places it, which the next frame's reflections light their
        hits with; None before a frame has written one."""
        if self._window is None or self._links is None or self._marks is None or self._block is None:
            return None
        return HeldCache(self._atlas[1 - self._atlas_write], self._links, self._marks, self._block)

    def debug_textures(self) -> dict[str, Texture]:
        """The rays' samples, the guide, the filtered light, the corrected colour, the diffuse light left uncovered and
        the irradiance cache, by name.

        For :mod:`~OpenGLContext.passes.device.debugtargets`.  The cache is the atlas the frame wrote (a texel for each
        face of each probe), the links between probes and the lights each cell counts.
        """
        if not self._textures:
            return {}
        found: dict[str, Texture] = {name: self._textures[name] for name in ('traced', 'corrected', 'diffuse')
                                     if name in self._textures}
        if self._guides is not None:
            found.update(self._guides.debug_textures())
        found.update(self._filter.debug_textures())
        if self._atlas and self._links is not None and self._light_cells is not None:
            found.update({'cache': self._atlas[1 - self._atlas_write], 'cache-links': self._links,
                          'cache-lights': self._light_cells})
        return found

    def release(self) -> None:
        """Give back the targets; the next call makes them again."""
        for each in (self._trace, self._compact, self._expand, self._cache_pass, self._lights_pass, self._links_pass,
                     self._filter, self._apply):
            each.release()
        self._textures = {}
        self._empty = None
        self._guides = None
        self._atlas = []
        self._marks = None
        self._links = self._light_cells = self._links_group = self._lights_group = None
        self._window = self._cell = self._cache_group = self._group = self._compact_group = self._expand_group = (
            self._size
        ) = None
        self._block = None
        self._settling.reset()
