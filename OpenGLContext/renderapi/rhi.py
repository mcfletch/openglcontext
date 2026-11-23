"""The render device interface: the objects every modern graphics API has.

Metal, Direct3D 12, Vulkan and WebGPU draw with the same kinds of object that
OpenGL hides behind its global state: buffers and textures made by a device,
pipelines that fix the shaders and every piece of fixed-function state before
a draw, bind groups that hand a pipeline its resources, and render passes that
say what is drawn into and what happens to it first.  This module is those
objects as plain data and abstract classes.  A backend implements :class:`Device`;
:mod:`OpenGLContext.renderapi.webgpu` is the WebGPU one.

Nothing here touches GL.  The GL and ES render passes keep calling GL; they are
not written against this interface.
"""
from __future__ import annotations

import abc
import enum
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np

__all__ = [
    'BindGroup', 'BindingLayout', 'BlendState', 'Buffer', 'BufferBinding',
    'BufferUsage', 'DepthState', 'Device', 'DeviceClosed', 'DeviceUnavailable',
    'ComputePassEncoder', 'ComputePipelineDescription', 'Frame', 'GpuTimer', 'Pipeline', 'PipelineDescription', 'Readback', 'RenderPassEncoder', 'Sampler',
    'SamplerBinding', 'Surface', 'SurfaceCapabilities', 'SurfaceLost', 'SurfaceOccluded', 'Texture', 'TextureBinding', 'TextureUsage',
    'VertexAttribute', 'VertexLayout', 'bytes_per_pixel',
]


class DeviceUnavailable(RuntimeError):
    """No device of the kind asked for can be made on this machine."""


class DeviceClosed(RuntimeError):
    """A device was used after :meth:`Device.close`."""


class BufferUsage(enum.Flag):
    """What a buffer is used for."""

    VERTEX = enum.auto()
    INDEX = enum.auto()
    UNIFORM = enum.auto()
    STORAGE = enum.auto()
    COPY_SRC = enum.auto()
    COPY_DST = enum.auto()
    INDIRECT = enum.auto()


class TextureUsage(enum.Flag):
    """What a texture is used for."""

    SAMPLED = enum.auto()
    RENDER = enum.auto()
    COPY_SRC = enum.auto()
    COPY_DST = enum.auto()


#: Bytes a pixel of each texture format takes.  Only ``depth32float`` of the depth formats
#: is readable and has an entry.
_PIXEL_BYTES = {
    'r8unorm': 1,
    'rg8unorm': 2,
    'rgba8unorm': 4,
    'rgba8unorm-srgb': 4,
    'bgra8unorm': 4,
    'bgra8unorm-srgb': 4,
    'r16float': 2,
    'rg16float': 4,
    'rgba16float': 8,
    'r32float': 4,
    'rg32float': 8,
    'rgba32float': 16,
    'r32uint': 4,
    'depth32float': 4,
}


def bytes_per_pixel(format: str) -> int:
    """The bytes one pixel of a colour ``format`` takes; ``ValueError`` for one not listed."""
    try:
        return _PIXEL_BYTES[format]
    except KeyError:
        raise ValueError('no pixel size is known for the texture format %r' % (format,)) from None


@dataclass(frozen=True)
class VertexAttribute:
    """One vertex input: its WebGPU ``format`` (``float32x3``), byte offset and shader location."""

    format: str
    offset: int
    location: int


@dataclass(frozen=True)
class VertexLayout:
    """One vertex buffer's layout: the bytes between vertices and the attributes in them."""

    stride: int
    attributes: tuple[VertexAttribute, ...]
    #: ``'vertex'`` for per-vertex data, ``'instance'`` for per-instance data.
    step: str = 'vertex'


@dataclass(frozen=True)
class BlendState:
    """How a fragment combines with the pixel under it."""

    source: str
    destination: str
    operation: str = 'add'
    alpha_source: str = 'one'
    alpha_destination: str = 'one-minus-src-alpha'

    @classmethod
    def alpha_over(cls) -> 'BlendState':
        """Straight alpha over what is there: ``src * a + dst * (1 - a)``."""
        return cls('src-alpha', 'one-minus-src-alpha')


@dataclass(frozen=True)
class DepthState:
    """Depth testing: whether the pass writes depth, and the comparison that passes."""

    write: bool = True
    compare: str = 'less'
    #: Added to every fragment's depth as ``bias`` smallest steps of the format plus
    #: ``slope_bias`` times the polygon's depth slope (GL's ``glPolygonOffset`` units and factor).
    bias: int = 0
    slope_bias: float = 0.0


_TOPOLOGIES = ('point-list', 'line-list', 'line-strip', 'triangle-list', 'triangle-strip')
_CULLS = ('none', 'front', 'back')
_BINDING_KINDS = ('uniform', 'storage', 'storage-write', 'texture', 'texture-array', 'texture-cube-array', 'texture-3d', 'sampler',
                  'depth-texture', 'depth-texture-array', 'depth-cube-array', 'comparison-sampler', 'texture-unfilterable')
_STAGES = ('vertex', 'fragment', 'both', 'compute')


@dataclass(frozen=True)
class BindingLayout:
    """One slot of a bind group a pipeline reads: its ``kind`` and the stages that see it."""

    index: int
    kind: str
    visibility: str
    #: For a buffer: the draw gives an offset into it, so one buffer holds
    #: every draw's block (see :attr:`Device.uniform_alignment`).
    dynamic: bool = False

    def __post_init__(self) -> None:
        if self.kind not in _BINDING_KINDS:
            raise ValueError('binding kind %r is not one of %s'
                             % (self.kind, ', '.join(map(repr, _BINDING_KINDS))))
        if self.visibility not in _STAGES:
            raise ValueError('binding visibility %r is not one of %s'
                             % (self.visibility, ', '.join(map(repr, _STAGES))))


@dataclass(frozen=True)
class PipelineDescription:
    """Everything a draw fixes before it starts: shaders, vertex inputs, state, targets.

    ``shader`` is the source of one module holding both entry points, in the
    language the device takes (WGSL for WebGPU).  A pipeline with a
    ``color_format`` of ``None`` writes depth only, and has a ``fragment_entry`` where its fragments may be discarded.  ``bind_groups`` declares each
    group's slots, in group order, so the layout does not depend on which of
    them an entry point happens to read.  ``color_format`` and ``depth_format``
    are the formats of the render pass the pipeline is used in; a
    ``depth_format`` of ``None`` is a pass with no depth buffer.  The pipeline writes
    ``color_format`` and ``extra_color_formats`` as its pass's colour targets, in that order.
    """

    shader: str
    vertex_entry: str
    fragment_entry: Optional[str]
    vertex_layouts: Sequence[VertexLayout] = ()
    bind_groups: Sequence[Sequence[BindingLayout]] = ()
    topology: str = 'triangle-list'
    cull: str = 'none'
    front_face: str = 'ccw'
    blend: Optional[BlendState] = None
    depth: Optional[DepthState] = None
    color_format: Optional[str] = 'rgba8unorm'
    depth_format: Optional[str] = None
    #: The formats of further colour targets, which the fragment entry writes to locations 1 and up
    #: and which blend as the first does.
    extra_color_formats: Sequence[str] = ()
    #: The values of the shader's pipeline-overridable constants (WGSL ``override``), by name.  The fragment stage is
    #: compiled with them, so a branch on one that is not taken costs the draw nothing.
    constants: Mapping[str, float] = field(default_factory=dict)
    #: Names the shader module in a compile error: the files it joins and the line each starts at.
    label: str = ''

    def __post_init__(self) -> None:
        if self.topology not in _TOPOLOGIES:
            raise ValueError('topology %r is not one of %s'
                             % (self.topology, ', '.join(map(repr, _TOPOLOGIES))))
        if self.cull not in _CULLS:
            raise ValueError('cull mode %r is not one of %s'
                             % (self.cull, ', '.join(map(repr, _CULLS))))
        if self.front_face not in ('ccw', 'cw'):
            raise ValueError("front_face %r is not 'ccw' or 'cw'" % (self.front_face,))


@dataclass(frozen=True)
class ComputePipelineDescription:
    """A compute shader's pipeline: the module's ``entry`` point and the slots of each bind group.

    ``constants`` are the values of the shader's pipeline-overridable constants (WGSL ``override``), by name.
    ``label`` names the shader module in a compile error.
    """

    shader: str
    entry: str
    bind_groups: Sequence[Sequence[BindingLayout]] = ()
    constants: Mapping[str, float] = field(default_factory=dict)
    label: str = ''


@dataclass(frozen=True)
class BufferBinding:
    """A buffer in slot ``index`` of a bind group.

    ``size`` is the bytes a draw sees; the whole buffer where it is None.  A
    dynamic binding names the size of one block, and each draw's offset says
    which block.
    """

    index: int
    buffer: 'Buffer'
    size: Optional[int] = None


@dataclass(frozen=True)
class TextureBinding:
    """A texture in slot ``index`` of a bind group.

    ``levels`` is ``(first, count)`` of the mip levels the group shows the shader, every level
    where it is None.  A pass that draws into one level and reads another of the same texture binds
    only the levels it reads.
    """

    index: int
    texture: 'Texture'
    levels: Optional[tuple[int, int]] = None


@dataclass(frozen=True)
class SamplerBinding:
    """A sampler in slot ``index`` of a bind group."""

    index: int
    sampler: 'Sampler'


class Buffer(abc.ABC):
    """A block of device memory."""

    size: int

    @abc.abstractmethod
    def write(self, data: Any, offset: int = 0) -> None:
        """Copy ``data``, an array or bytes, into the buffer at byte ``offset``."""


class Texture(abc.ABC):
    """A device image."""

    width: int
    height: int
    format: str
    #: The array layers, or 0 for a plain 2D texture.
    layers: int
    #: Whether a bind group sees the layers as cube maps, six to a cube, in the order +x, -x, +y, -y, +z, -z.
    cube: bool
    #: The mip levels, each half the size of the one before (1 for no chain).
    mip_levels: int
    #: The slices of a 3D texture, or 0 for a texture that is not one.
    depth: int

    @abc.abstractmethod
    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None:
        """Copy a ``(height, width, channels)`` array into mip ``level`` of ``layer``, its first texel at ``(x, y)``.

        ``ValueError`` where the array does not fit the level or its format, or the level is past the chain,
        or the layer is past the array.  A level is ``max(size >> level, 1)`` texels on each side.  A 3D
        texture is written a slice at a time, ``layer`` naming the slice.
        """


class Sampler:
    """How a shader reads a texture: filtering and edge behaviour."""


class Pipeline:
    """Shaders and fixed-function state, compiled once."""


class BindGroup:
    """The resources one group of a pipeline reads."""


class RenderPassEncoder(abc.ABC):
    """The commands of one render pass."""

    @abc.abstractmethod
    def set_area(self, x: int, y: int, width: int, height: int) -> None:
        """Draw into the rectangle ``(x, y, width, height)`` of the target, counted in pixels from its top left.

        The viewport and the scissor rectangle are both set to it: clip space maps onto the rectangle, and nothing is
        written outside it.  A pass draws into the whole target until this is called.
        """

    @abc.abstractmethod
    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        """Map clip space onto the rectangle ``(x, y, width, height)`` of the target, counted in pixels from its top left."""

    @abc.abstractmethod
    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        """Write nothing outside the rectangle ``(x, y, width, height)`` of the target, counted in pixels from its top left."""

    @abc.abstractmethod
    def set_pipeline(self, pipeline: Pipeline) -> None:
        """Draw with ``pipeline`` from here."""

    @abc.abstractmethod
    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        """Give group ``index`` of the pipeline ``group``.

        ``offsets`` are the byte offsets into the group's dynamic buffers, in
        slot order, each a multiple of :attr:`Device.uniform_alignment`.
        """

    @abc.abstractmethod
    def set_vertex_buffer(self, slot: int, buffer: Buffer) -> None:
        """Read vertex buffer ``slot`` from ``buffer``."""

    @abc.abstractmethod
    def set_index_buffer(self, buffer: Buffer, format: str = 'uint32') -> None:
        """Read indices of ``format`` (``uint16`` or ``uint32``) from ``buffer``."""

    @abc.abstractmethod
    def draw(self, vertex_count: int, instance_count: int = 1, first_instance: int = 0, *,
             first_vertex: int = 0) -> None:
        """Draw ``vertex_count`` vertices from ``first_vertex``, ``instance_count`` times.

        A shader's instance index starts at ``first_instance`` and counts up from there.
        """

    @abc.abstractmethod
    def draw_indexed(self, index_count: int, instance_count: int = 1, first_instance: int = 0, *,
                     first_index: int = 0, base_vertex: int = 0) -> None:
        """Draw ``index_count`` indices of the bound index buffer from ``first_index``, ``instance_count`` times from ``first_instance``.

        ``base_vertex`` is added to each index before it reads a vertex.
        """

    @abc.abstractmethod
    def draw_indirect(self, buffer: Buffer, offset: int = 0, indexed: bool = False) -> None:
        """Draw with the arguments held in an ``INDIRECT`` buffer at byte ``offset``: four 32-bit words, or five where ``indexed``."""


class ComputePassEncoder(abc.ABC):
    """The commands of one compute pass."""

    @abc.abstractmethod
    def set_pipeline(self, pipeline: Pipeline) -> None:
        """Dispatch with ``pipeline`` from here."""

    @abc.abstractmethod
    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        """Give group ``index`` of the pipeline ``group``; ``offsets`` are as :meth:`RenderPassEncoder.set_bind_group`'s."""

    @abc.abstractmethod
    def dispatch(self, x: int, y: int = 1, z: int = 1) -> None:
        """Run ``x`` by ``y`` by ``z`` workgroups."""


class Readback(abc.ABC):
    """Texels a frame copies out of textures, to be read once the GPU has finished the frame.

    :meth:`Frame.read_texels` records the copies; the device starts the read when the frame is submitted.
    The CPU does not wait for the GPU until :meth:`result` is called, so a caller polls :meth:`ready`
    on the frames that follow, or asks for the result at once where it must have it.
    """

    @abc.abstractmethod
    def ready(self) -> bool:
        """Whether :meth:`result` returns without waiting for the GPU."""

    @abc.abstractmethod
    def result(self) -> list[np.ndarray]:
        """For each read of :meth:`Frame.read_texels`, a ``(points, channels)`` array of its texels, waiting if need be.

        8-bit formats read as ``uint8``, float formats as ``float32`` and 32-bit integer formats as
        ``uint32``.  The staging memory goes back to the device, so the result is asked for once.
        """

    @abc.abstractmethod
    def release(self) -> None:
        """Give the staging memory back without reading it; safe after :meth:`result`."""


class GpuTimer(abc.ABC):
    """The GPU time of the passes a frame records between two timestamps, read a frame or more late.

    A frame is timed by :meth:`Frame.stamp` at index 0 before the passes and at index 1 after them, and :meth:`Frame.resolve` after both; the
    answer is ready once the GPU has finished the frame, and :meth:`poll` collects it with no wait.  A timer holds one measurement at a time:
    while one is outstanding (:attr:`idle` false) a frame is not timed.  Made by :meth:`Device.create_timer`.
    """

    #: The newest measurement in milliseconds, or None before the first.
    milliseconds: Optional[float] = None
    #: How many measurements have been read; 0 before the first.
    reading = 0
    #: The ``tag`` the newest measurement's frame was resolved with: the setting that frame was drawn at.
    tag: Any = None

    @property
    @abc.abstractmethod
    def idle(self) -> bool:
        """Whether no measurement is outstanding, so that the next frame may be timed."""

    @abc.abstractmethod
    def poll(self) -> None:
        """Collect the outstanding measurement if the GPU has finished it, without waiting."""

    @abc.abstractmethod
    def wait(self) -> None:
        """Collect the outstanding measurement, waiting for the GPU, and return at once where there is none."""


class Frame(abc.ABC):
    """The commands recorded for one submission."""

    def compute_pass(self) -> AbstractContextManager[ComputePassEncoder]:
        """A compute pass of this frame, as a ``with`` block that yields its :class:`ComputePassEncoder`.

        A buffer a compute pass writes can be read by a render pass recorded after it.  A device with no compute
        raises :class:`DeviceUnavailable`.
        """
        raise DeviceUnavailable('this device has no compute passes')

    @abc.abstractmethod
    def stamp(self, timer: GpuTimer, index: int) -> None:
        """Write timestamp ``index`` (0 or 1) of ``timer`` where the GPU reaches this point of the frame."""

    @abc.abstractmethod
    def resolve(self, timer: GpuTimer, tag: Any = None) -> None:
        """Make the two timestamps of ``timer`` a measurement, read once the frame is submitted; ``tag`` is kept with it."""

    @abc.abstractmethod
    def read_texels(self, reads: Sequence[tuple[Texture, Sequence[tuple[int, int]]]]) -> Readback:
        """Copy single texels out of textures, after the passes recorded so far.

        Each read is a texture and the ``(x, y)`` texels of its level 0, first row at the top.  The
        texels must be inside the texture and of a 4-byte format, and the texture must be a copy
        source.  Nothing is read until the frame is submitted; see :class:`Readback`.
        """

    def copy_buffer(self, source: Buffer, destination: Buffer, size: int, source_offset: int = 0,
                    destination_offset: int = 0) -> None:
        """Copy ``size`` bytes of ``source`` from ``source_offset`` to ``destination`` at ``destination_offset``, after the passes recorded so far.

        The source is a copy source, and the size and both offsets are multiples of 4 inside their buffers.
        """
        raise DeviceUnavailable('this device has no buffer copies')

    @abc.abstractmethod
    def copy_texture(self, source: Texture, destination: Texture, width: int, height: int,
                     source_origin: tuple[int, int] = (0, 0), destination_origin: tuple[int, int] = (0, 0),
                     source_level: int = 0, destination_level: int = 0) -> None:
        """Copy ``width`` by ``height`` texels of ``source`` to ``destination``, after the passes recorded so far.

        Both textures have the same format and the rectangles are inside them; the source is a copy source and
        the destination a copy destination.  Origins are in texels from the top left.
        """

    @abc.abstractmethod
    def render_pass(
        self, color: Optional[Texture], depth: Optional[Texture] = None,
        clear: Optional[Sequence[float]] = (0.0, 0.0, 0.0, 1.0), depth_layer: int = 0,
        color_layer: int = 0, color_level: int = 0, keep_depth: bool = False,
        extra_colors: Sequence[Texture] = (), extra_clears: Sequence[Optional[Sequence[float]]] = (),
        depth_clear: float = 1.0, depth_read_only: bool = False,
    ) -> AbstractContextManager[RenderPassEncoder]:
        """A pass drawing into ``color`` and ``depth``, cleared first.

        ``clear`` is the colour the target starts as, and ``None`` keeps what
        it held.  Depth, where there is a texture, starts at 1 and is
        layer ``depth_layer`` of an array.  ``color`` may be None for a pass
        that writes depth alone; a pass has a colour or a depth target.  A colour
        texture of layers or mip levels is drawn into at ``color_layer`` and
        ``color_level``, and the pass is the size of that level.  With ``keep_depth`` the depth
        texture keeps what it held, as the colour does for a ``clear`` of None.  ``extra_colors``
        are further plain 2D colour targets of the same size, drawn into beside ``color``; each is
        cleared to the entry of ``extra_clears`` at its position (None keeps it) and, where there is no
        such entry, is cleared and kept with ``color``.  The depth starts as ``depth_clear``.  With ``depth_read_only``
        the depth keeps what it held, is tested against and not written, and a draw of the pass may bind the same texture
        as a sampled texture.  Use as a ``with`` block; the pass ends when it does.
        """


class SurfaceLost(RuntimeError):
    """A surface could not hand out a texture: it is outdated by a resize, or the platform has lost it."""


class SurfaceOccluded(RuntimeError):
    """A surface has nothing to show this frame (its window is hidden or covered): the frame is skipped and the surface stays configured."""


@dataclass(frozen=True)
class SurfaceCapabilities:
    """What a surface can be configured with: its texture ``formats`` and the ``present_modes`` it offers."""

    formats: tuple[str, ...]
    present_modes: tuple[str, ...]


class Surface(abc.ABC):
    """Where a window's frames are presented: a texture to draw into for each frame, and a swap.

    A surface is configured with a format, a size and a present mode (``fifo`` waits for the display's
    refresh, ``mailbox`` presents the newest frame at the refresh, ``immediate`` presents at once), asked
    for the texture of the next frame, and told to present it.  It is configured again when the window's
    size changes or the present mode does.
    """

    @abc.abstractmethod
    def capabilities(self) -> SurfaceCapabilities:
        """The formats and present modes this surface supports."""

    @abc.abstractmethod
    def configure(self, format: str, size: tuple[int, int], present_mode: str) -> None:
        """Make the textures the surface hands out ``format``, ``size`` pixels, presented in ``present_mode``."""

    @abc.abstractmethod
    def acquire(self) -> Texture:
        """The texture of the next frame, a render target; :class:`SurfaceLost` where there is none."""

    @abc.abstractmethod
    def present(self) -> None:
        """Show the texture last acquired."""

    @abc.abstractmethod
    def close(self) -> None:
        """Let the surface go."""


class Device(abc.ABC):
    """A graphics device: makes resources, records frames, submits them."""

    #: The API this device is: ``'webgpu'``.
    api: str
    #: A line naming the adapter, for a log.
    description: str
    #: Whether the adapter is a CPU rasteriser.
    software: bool = False
    #: Why the driver took the device away, or None while it is usable.  Every call on a lost device
    #: raises :class:`DeviceClosed`; a window system makes another device and the pass starts its resources again.
    lost: Optional[str] = None
    #: The multiple a dynamic uniform offset has to be.
    uniform_alignment: int
    #: The most bytes of one storage buffer a bind group can show a shader.
    storage_limit: int
    #: The most storage buffers the bind groups of one shader stage can show it; the 8 every WebGPU device has.
    storage_stage_limit: int = 8
    #: The most sampled textures the bind groups of one shader stage can show it; the 16 every WebGPU device has.
    texture_stage_limit: int = 16
    #: Whether a shader can read one texel of a depth texture without a sampler, which wgpu's OpenGL backend cannot.
    depth_texel_reads: bool = True

    def can_render_to(self, format: str) -> bool:
        """Whether a texture of ``format`` can be a colour target of a pass and be sampled."""
        return True

    def create_compute_pipeline(self, description: ComputePipelineDescription) -> Pipeline:
        """A compute pipeline; :class:`DeviceUnavailable` where the device has no compute."""
        raise DeviceUnavailable('this device has no compute pipelines')

    @abc.abstractmethod
    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None) -> Buffer:
        """A buffer of ``size`` bytes, or of ``data``'s size holding ``data``."""

    @abc.abstractmethod
    def create_texture(self, width: int, height: int, format: str, usage: TextureUsage,
                       layers: int = 0, mip_levels: int = 1, cube: bool = False, depth: int = 0) -> Texture:
        """A 2D texture; with ``layers`` of 1 or more, an array of that many, which a bind group sees whole.

        With ``depth`` of 1 or more the texture is 3D, ``depth`` slices of ``width`` by ``height`` texels,
        with one mip level and no layers.

        With ``cube`` the layers are cube maps, six each, and a bind group sees an array of cubes; a pass
        still draws into one layer at a time.  ``ValueError`` where the layers are not a multiple of six.

        ``mip_levels`` levels are allocated, and each is written with :meth:`Texture.write`.
        """

    @abc.abstractmethod
    def create_sampler(self, filter: str = 'linear', wrap: str = 'repeat',
                       compare: Optional[str] = None, *, min_filter: Optional[str] = None,
                       mipmap: Optional[str] = None, wrap_t: Optional[str] = None,
                       mip_levels: Optional[int] = None, wrap_r: Optional[str] = None) -> Sampler:
        """A sampler: ``filter`` is ``nearest`` or ``linear``, ``wrap`` is ``repeat``, ``clamp`` or ``mirror``.

        ``filter`` is the magnification filter and, unless ``min_filter`` names another, the
        minification one.  ``mipmap`` is the filter between mip levels and defaults to ``filter``;
        ``mip_levels`` is how many levels the sampler reads, so 1 reads level 0 alone.  ``wrap``
        is the edge behaviour along s, and along t too unless ``wrap_t`` names another; ``wrap_r`` is the
        behaviour along the depth of a 3D texture, ``wrap`` where it is None.
        ``compare`` makes a comparison sampler for depth textures, with the
        comparison that passes (``less-equal``): the lookup is 1 where it does,
        and 0 where it does not, filtered between texels.
        """

    @abc.abstractmethod
    def create_pipeline(self, description: PipelineDescription) -> Pipeline:
        """Compile a pipeline."""

    @abc.abstractmethod
    def create_bind_group(self, pipeline: Pipeline, index: int, entries: Sequence[Any]) -> BindGroup:
        """Group ``index`` of ``pipeline`` filled with ``entries``, which are bindings."""

    @abc.abstractmethod
    def begin_frame(self) -> Frame:
        """Start recording commands."""

    @abc.abstractmethod
    def submit(self, frame: Frame) -> None:
        """Run what ``frame`` recorded."""

    @abc.abstractmethod
    def read_texture(self, texture: Texture, layer: int = 0, level: int = 0,
                     region: Optional[tuple[int, int, int, int]] = None) -> np.ndarray:
        """Mip ``level`` of ``layer`` of ``texture`` as a ``(height, width, channels)`` array, top row first.

        ``region`` is ``(x, y, width, height)`` of the level to read, the whole level where it is None.
        8-bit formats read as ``uint8``, float formats as ``float32`` and 32-bit integer formats as ``uint32``.
        """

    def create_timer(self) -> Optional[GpuTimer]:
        """A timer for the GPU time of a stretch of a frame, or None where the adapter has no timestamp queries."""
        return None

    @abc.abstractmethod
    def close(self) -> None:
        """Release the device; later use raises :class:`DeviceClosed`."""
