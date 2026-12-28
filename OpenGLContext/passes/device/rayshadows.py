"""Shadows traced by ray query for the raster pass, on a device with ray queries.

:class:`RayShadows` holds the block the lit surface reads
(``shaders/slang/_lit_rays.slang``) beside the frame's ray scene
(:mod:`~OpenGLContext.passes.device.rayrecords`): which lights cast, and how far a ray
starts off a surface.  :class:`ShadowMask` traces the shadows of the surfaces a
view's prepass drew (``shaders/slang/rt_shadow_mask.slang``), one ray a pixel
however often it is drawn over, for the colour passes to read.  The rays of the
first lights start off a surface found from the depth alone, and those of the
rest off the vertex normal the prepass writes for them (:data:`NORMAL_ENTRY`).
It names no graphics API.

See ``docs/vulkan.rst#vulkan-ray-shadows``.
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.scenegraph.light import DirectionalLight
from OpenGLContext.passes.device.lightselection import LightSelect
from OpenGLContext.passes.device.rayrecords import FrameRays, alpha_layout
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, ComputeScreenPass, ScreenPass
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, ShaderStages, Texture,
    TextureBinding, TextureFormat, TextureUsage,
)
from OpenGLContext.render.rays import AccelerationBinding

__all__ = ['BIAS', 'CUTOUT_INSTANCED_NORMAL_ENTRY', 'CUTOUT_NORMAL_ENTRY', 'FILTER_STEPS', 'GROUP', 'MASK_LIGHTS',
           'MASKED_LIGHTS', 'NORMAL_ENTRY', 'NORMAL_FORMAT',
           'OWN_RAYS', 'REACH', 'RayShadows', 'SampledShadows', 'ShadowMask', 'casting_mask', 'mark_sampled']

#: The bind group of the lit pipelines that trace, group 4: the ray scene, the block, the first texture of the mask the
#: shadow pass traced, the sampled shadows, the light selection, the mask's second texture and the alpha test's records
#: and textures.
GROUP = (
    BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.TEXTURE_UNFILTERABLE, ShaderStages.FRAGMENT),
    BindingLayout(3, BindingKind.TEXTURE_UNFILTERABLE, ShaderStages.FRAGMENT),
    BindingLayout(4, BindingKind.STORAGE, ShaderStages.FRAGMENT),
    BindingLayout(5, BindingKind.TEXTURE_UNFILTERABLE, ShaderStages.FRAGMENT),
    *alpha_layout(6),
)
#: The shadow pass's own group: the ray scene, the block and the view's ``Frame`` block.
_MASK_GROUP = (
    BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
    BindingLayout(3, BindingKind.STORAGE, ShaderStages.FRAGMENT),
    *alpha_layout(4),
)
#: The bytes of the shadow pass's ``MaskView`` block: a matrix and a vector.
_VIEW_BYTES = 64 + 16
#: How far a ray starts off its surface, in world units.
BIAS = 0.005
#: The lights a shadow mask holds, a channel each of its two textures of four (``MASKED_LIGHTS`` of
#: ``_ray_shadow.slang``).
MASKED_LIGHTS = 8
#: How a pixel reads the records of the lights each block of pixels chose, added together in the shadows' block
#: (``_ray_shadow.slang``): records made for half the blocks a frame, and the nearest block's record for a pixel that no
#: block shows.
SELECTION_SHARED, SELECTION_NEAREST = 1.0, 2.0
#: The lights the shadow mask traces from the depth alone where the definition's ``shadowing.maskLights`` names none: it
#: traces those after them from the surfaces' vertex normals.
MASK_LIGHTS = 4
#: The lights that are given a ray of their own, in the order of the lamps: the shadow mask's channels.  A frame with
#: more of them than its mask holds has its surfaces trace the others themselves, in pipelines made for it.
OWN_RAYS = 8
#: The attachment a depth prepass writes the surfaces' vertex normals into, octahedral, and the fragment entries of
#: ``pbr_lit.slang`` that write it: for a draw that cannot discard, and for one that may, of one and an instanced group.
NORMAL_FORMAT = TextureFormat.RG16_FLOAT
NORMAL_ENTRY = 'fragment_depth_normal'
CUTOUT_NORMAL_ENTRY = 'fragment_depth_cutout_normal'
CUTOUT_INSTANCED_NORMAL_ENTRY = 'fragment_instanced_depth_cutout_normal'
_DIRECTIONAL = 1
_KIND, _SAMPLED = 0, 22
#: How far a ray toward a directional light goes.
REACH = 10000.0
_BLOCK_BYTES = 32


def _casts(node: Any) -> bool:
    return bool(getattr(node, 'shadows', True))


def casting_mask(lamps: list, slots: dict[int, int]) -> int:
    """A bit for each light slot whose lamp casts a shadow of its own: ``slots`` maps a lamp's index in ``lamps`` to its
    slot.

    The lights that cast are given a ray each up to :data:`OWN_RAYS` of them, the directional lights first and then in
    the order of the lamps; a frame with more gives the rest a sampled shadow (:func:`sampled_records`).  Only the first
    32 slots have a bit.
    """
    mask = 0
    held = 0
    for lamp, slot in sorted(slots.items(), key=lambda each: (not isinstance(lamps[each[0]][0], DirectionalLight),
                                                              each[1])):
        if held < OWN_RAYS and slot < 32 and _casts(lamps[lamp][0]):
            mask |= 1 << slot
            held += 1
    return mask


def mark_sampled(lamps: list, slots: dict[int, int], rows: np.ndarray, own: int) -> None:
    """Mark in ``rows`` (the light buffer's rows of a view) each point or spot light that casts and has no ray of its
    own as sampled.

    ``own`` is :func:`casting_mask`'s answer and ``slots`` maps a lamp's index in ``lamps`` to its row.
    """
    for lamp, slot in slots.items():
        has_ray = slot < 32 and bool(own >> slot & 1)
        if not has_ray and _casts(lamps[lamp][0]) and rows[slot, _KIND] != _DIRECTIONAL:
            rows[slot, _SAMPLED] = 1.0


class RayShadows:
    """The block that says which lights of a frame trace, over the frame's
    :class:`~OpenGLContext.passes.device.rayrecords.FrameRays`.

    It also holds the buffer of the records that say which lights shade each 2 by 2 pixels of the view
    (:class:`~OpenGLContext.passes.device.lightselection.LightSelect`), which the lit surfaces read beside the mask.
    """

    def __init__(self, rays: FrameRays) -> None:
        self.rays = rays
        self.block = rays.device.create_buffer(BufferUsage.UNIFORM, _BLOCK_BYTES)
        self._none = rays.device.create_buffer(BufferUsage.STORAGE, 256)
        self._selection: Optional[Buffer] = None
        self._selected = 0

    @property
    def serial(self) -> tuple[int, int]:
        """Counts the changes of the ray scene and of the records' buffer, so that a bind group naming them is made
        again with the next.
        """
        return (self.rays.serial, self._selected)

    @property
    def selection(self) -> Buffer:
        """The buffer of the view's records, or a buffer of none where no pass has made them."""
        return self._none if self._selection is None else self._selection

    @selection.setter
    def selection(self, records: Buffer) -> None:
        if records is not self._selection:
            self._selection = records
            self._selected += 1

    def update(self, mask: int, seed: int = 0, through: bool = False, coarse: bool = False,
               from_depth: int = MASK_LIGHTS,
               shared: bool = False, nearest: bool = False) -> None:
        """The ``mask`` of the lights that trace toward the casters, the frame's number ``seed`` the sampled shadows'
        choices are made with, and whether the frame has translucent surfaces, whose far side the shadow mask then
        traces from the light.

        With ``coarse`` the rays toward the lights meet the copies of the masked meshes
        (``OPENGLCONTEXT_RAY_ALPHA=coarse``) in place of the meshes. ``from_depth`` is the lights the shadow mask traces
        from the depth alone, 0 to :data:`MASKED_LIGHTS`. ``shared`` says the records of the lights each block of pixels
        chose are made for half the blocks a frame (``lights.sampleShare`` 2), so a surface weighs the records about its
        own as well, and ``nearest`` that a pixel no block shows takes the nearest block's record
        (``lights.sampleNearest``).
        """
        block = np.zeros(8, np.float32)
        block[:4] = np.array([mask, seed & 0xFFFFFFFF, int(through), int(coarse)], np.uint32).view(np.float32)
        block[4:8] = (BIAS, REACH, min(max(int(from_depth), 0), MASKED_LIGHTS),
                      SELECTION_SHARED * shared + SELECTION_NEAREST * nearest)
        self.block.write(block)

    def bindings(self, mask: Texture, sampled: Texture, second: Texture) -> list[Any]:
        """The bindings of :data:`GROUP`: ``mask`` and ``second`` the shadow mask's two textures and ``sampled`` the
        filtered sampled shadows, which the surfaces that read them read."""
        return [AccelerationBinding(0, self.rays.scene), BufferBinding(1, self.block, size=_BLOCK_BYTES),
                TextureBinding(2, mask),
                TextureBinding(3, sampled), BufferBinding(4, self.selection), TextureBinding(5, second),
                *self.rays.alpha_bindings(6)]


class ShadowMask:
    """The shadow pass of a view: two textures of what the lights with a ray of their own reach of each surface its
    prepass drew, the first four lights in the channels of the first and the next four in the second."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._pass = ComputeScreenPass(device, 'rt_shadow_mask', 'mask_compute', 2, (DEPTH, COLOUR), _VIEW_BYTES,
                                       further=_MASK_GROUP)
        self._frame = device.create_buffer(BufferUsage.UNIFORM, framescene.FRAME_BYTES)
        self._normals: Optional[Texture] = None
        #: What the pass binds for the normals of a frame whose lights are all traced from the depth.
        self._no_normals = device.create_texture(1, 1, NORMAL_FORMAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        self._texture: Optional[Texture] = None
        self._second: Optional[Texture] = None
        self._group: Optional[tuple[tuple[tuple[int, int], Buffer], BindGroup]] = None

    @property
    def texture(self) -> Optional[Texture]:
        """The first texture of the mask the last frame traced, the lights of its first four channels; None before one
        has.
        """
        return self._texture

    @property
    def second(self) -> Optional[Texture]:
        """The second texture of the mask the last frame traced, the lights of the four channels after; None before one
        has.
        """
        return self._second

    def normals_for(self, size: tuple[int, int]) -> Texture:
        """The attachment a prepass of ``size`` texels writes its surfaces' vertex normals into, made again where the
        size changed.
        """
        if self._normals is None or (self._normals.width, self._normals.height) != size:
            self._normals = self._device.create_texture(*size, NORMAL_FORMAT, TextureUsage.RENDER
                                                        | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
            self._pass.release()
        return self._normals

    def debug_textures(self) -> dict[str, Texture]:
        """The mask's textures by name, for :mod:`~OpenGLContext.passes.device.debugtargets`; empty before a frame has
        traced one.
        """
        if self._texture is None or self._second is None:
            return {}
        found = {'mask': self._texture, 'mask-second': self._second}
        if self._normals is not None:
            found['normals'] = self._normals
        return found

    def run(self, frame: Frame, depth: Texture, projection: np.ndarray, frame_block: bytes, shadows: RayShadows,
            lights: Buffer, normals: Optional[Texture] = None) -> Texture:
        """Record the pass over the prepass's ``depth``; the mask's first texture, the size of the view's targets
        (:attr:`second` is the other).

        ``projection`` is the row-vector projection the frame is drawn with, ``frame_block`` the view's ``Frame`` block
        and ``lights`` the frame's light buffer.  ``normals`` is the texture of :meth:`normals_for` that the prepass
        wrote, which a frame with more lights of a ray of their own than are traced from the depth passes.
        """
        size = (depth.width, depth.height)
        if self._texture is None or self._second is None or (self._texture.width, self._texture.height) != size:
            self._texture, self._second = (self._device.create_texture(
                *size, TextureFormat.RGBA8_UNORM, TextureUsage.STORAGE | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
                for _ in range(2))
            self._pass.release()
        self._frame.write(frame_block)
        if self._group is None or self._group[0] != (shadows.serial, lights):
            self._group = ((shadows.serial, lights), self._pass.group([
                AccelerationBinding(0, shadows.rays.scene), BufferBinding(1, shadows.block, size=_BLOCK_BYTES),
                BufferBinding(2, self._frame, size=framescene.FRAME_BYTES), BufferBinding(3, lights),
                *shadows.rays.alpha_bindings(4)]))
        block = (framescene.matrix_bytes(framescene.inverse_of(np.asarray(projection, dtype=np.float64)))
                 + np.array([1.0 / size[0], 1.0 / size[1], 0.0, 0.0], np.float32).tobytes())
        self._pass.run(frame, (self._texture, self._second), block,
                       (depth, self._no_normals if normals is None else normals), further=self._group[1])
        return self._texture


#: The bytes of the sampled shadow pass's ``SampleView`` block: a matrix and a vector.
_SAMPLE_BYTES = 64 + 16
#: The bytes of the filter's ``FilterView`` block: a matrix and two vectors.
_FILTER_BYTES = 64 + 32
#: The pixels between the taps of each step of the filter: four steps reach 15 pixels about a pixel.
FILTER_STEPS = (1, 2, 4, 8)
_SAMPLE_GROUP = (
    BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
    BindingLayout(3, BindingKind.STORAGE, ShaderStages.FRAGMENT),
    BindingLayout(4, BindingKind.STORAGE, ShaderStages.FRAGMENT),
    BindingLayout(5, BindingKind.STORAGE, ShaderStages.FRAGMENT),
    *alpha_layout(6),
)
_TARGET = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC


class SampledShadows:
    """The shadows of the lights that have no ray of their own, traced once for each 2 by 2 pixels and filtered, for a
    view's lit surfaces to read.

    :meth:`run` records ``shaders/slang/rt_shadow_sampled.slang`` over the prepass's depth, then :data:`FILTER_STEPS`
    steps of ``rt_shadow_filter.slang``; the answer is a texture, half the size of ``depth``, of the share of the light
    of the sampled lights that reaches each pixel, in each colour channel, and the eye distance of the surface in its
    alpha.
    """

    def __init__(self, device: Device) -> None:
        self._device = device
        self._sample = ComputeScreenPass(device, 'rt_shadow_sampled', 'sample_compute', 2, (DEPTH,), _SAMPLE_BYTES,
                                         further=_SAMPLE_GROUP)
        # a pass writes its block once a frame, so each step of the filter is a pass of its own
        self._filters = [ScreenPass(device, 'rt_shadow_filter', 'filter_fragment', (TextureFormat.RGBA16_FLOAT,),
                                    (COLOUR, COLOUR),
                                    _FILTER_BYTES) for _ in FILTER_STEPS]
        self._frame = device.create_buffer(BufferUsage.UNIFORM, framescene.FRAME_BYTES)
        self._select = LightSelect(device)
        self._textures: Optional[tuple[Texture, Texture, Texture]] = None
        self._result: Optional[Texture] = None
        self._group: Optional[tuple[tuple[object, ...], BindGroup]] = None

    def debug_textures(self) -> dict[str, Texture]:
        """The filtered shares and the normals the samples were taken with, by name, for
        :mod:`~OpenGLContext.passes.device.debugtargets`.
        """
        if self._result is None or self._textures is None:
            return {}
        return {'filtered': self._result, 'normals': self._textures[2]}

    def run(self, frame: Frame, depth: Texture, projection: np.ndarray, frame_block: bytes, shadows: RayShadows,
            lights: Buffer, tiles: Buffer, sampled: bool = True, share: int = 1, count: int = 0) -> Optional[Texture]:
        """Record the passes; the texture of the filtered shares, half the size of ``depth``, or None where ``sampled``
        is false.

        ``projection`` is the row-vector projection the frame is drawn with, ``frame_block`` the view's ``Frame`` block,
        and ``lights`` and ``tiles`` the frame's light buffer and tile buffer.  The pass that chooses the lights of each
        2 by 2 pixels (:class:`~OpenGLContext.passes.device.lightselection.LightSelect`) runs first, and its records are
        what the sampled lights' rays are traced from; they are left in ``shadows.selection`` for the lit surfaces.  A
        ``share`` of 2 chooses for half the blocks a frame, of a view of ``count`` lights.
        """
        records = self._select.run(frame, depth, projection, frame_block, shadows.block, self._frame, lights, tiles,
                                   share, count)
        shadows.selection = records
        if not sampled:
            return None
        size = (depth.width, depth.height)
        half = (max(1, (size[0] + 1) // 2), max(1, (size[1] + 1) // 2))
        if self._textures is None or (self._textures[0].width, self._textures[0].height) != half:
            # the samples and their normals are written by a compute pass, and the filter's steps draw into the samples
            # and the other
            usages = (_TARGET | TextureUsage.STORAGE, _TARGET, _TARGET | TextureUsage.STORAGE)
            self._textures = tuple(self._device.create_texture(*half, TextureFormat.RGBA16_FLOAT, usage)
                                   for usage in usages)  # type: ignore[assignment]  # three textures
            self.release()
        assert self._textures is not None
        first, second, normals = self._textures
        key = (shadows.serial, lights, tiles, records)
        if self._group is None or self._group[0] != key:
            self._group = (key, self._sample.group([
                AccelerationBinding(0, shadows.rays.scene), BufferBinding(1, shadows.block, size=_BLOCK_BYTES),
                BufferBinding(2, self._frame, size=framescene.FRAME_BYTES), BufferBinding(3, lights),
                BufferBinding(4, tiles),
                BufferBinding(5, records), *shadows.rays.alpha_bindings(6)]))
        inverse = framescene.matrix_bytes(framescene.inverse_of(np.asarray(projection, dtype=np.float64)))
        texel = np.array([1.0 / size[0], 1.0 / size[1], half[0], half[1]], np.float32).tobytes()
        self._sample.run(frame, (first, normals), inverse + texel, (depth,), further=self._group[1])
        source, target = first, second
        for each, step in zip(self._filters, FILTER_STEPS, strict=True):
            block = inverse + texel + np.array([step, 0.0, 0.0, 0.0], np.float32).tobytes()
            each.run(frame, (target,), block, (source, normals))
            source, target = target, source
        self._result = source
        return source

    def release(self) -> None:
        """Forget the bind groups, which hold the textures they were made for."""
        self._sample.release()
        for each in self._filters:
            each.release()
        self._select.release()
        self._group = None
