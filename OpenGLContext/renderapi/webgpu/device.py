"""A render device over wgpu-py, which reaches Vulkan, Metal and Direct3D 12.

:meth:`WebGPUDevice.create` chooses an adapter and makes the device.  The
choice follows the EGL window system's policy so that one environment drives
both: ``LIBGL_ALWAYS_SOFTWARE`` asks for a CPU adapter (lavapipe, llvmpipe),
and ``OPENGLCONTEXT_WEBGPU_ADAPTER`` names one by ``software`` or ``hardware``, a
backend (``vulkan``, ``opengl``, ``metal``, ``d3d12``) or a part of its device
name, and combines them with ``:`` as in ``hardware:vulkan``.
"""
from __future__ import annotations

import importlib.metadata
import logging
import threading
import weakref
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from typing import Any, Iterator, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.renderapi.webgpu import glbackend
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, BlendFactor, BlendState, Buffer, BufferBinding, BufferUsage, CompareFunction,
    ComputePassEncoder, ComputePipelineDescription, DepthState, Device, DeviceClosed, DeviceUnavailable, Frame,
    GpuTimer, IndexFormat, Pipeline, PipelineDescription, PrimitiveTopology, Program, Readback, RenderPassEncoder,
    Sampler, SamplerBinding, ShaderStage, ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage,
)

log = logging.getLogger(__name__)

__all__ = ['ADAPTER_VARIABLE', 'WebGPUDevice', 'choose_adapter', 'held_devices', 'is_hardware', 'is_software']

#: Names the adapter: ``software``, ``hardware``, a backend, or text found in the device name, joined by ``:``.
ADAPTER_VARIABLE = 'OPENGLCONTEXT_WEBGPU_ADAPTER'

#: wgpu's names for the filters, wraps and stages the interface spells its own way.
_WRAP = {'repeat': 'repeat', 'clamp': 'clamp-to-edge', 'mirror': 'mirror-repeat'}
#: The spellings of an environment variable that mean no.
_OFF = ('', '0', 'false', 'no', 'off')
#: The factors WebGPU has no name for, each with the one that reads the same number where the blend colour is its alpha four times.
_CONSTANT_ALPHA = {BlendFactor.CONSTANT_ALPHA: BlendFactor.CONSTANT_COLOR,
                   BlendFactor.ONE_MINUS_CONSTANT_ALPHA: BlendFactor.ONE_MINUS_CONSTANT_COLOR}
#: What a slot of each kind of binding is in a bind group layout: wgpu's key for the entry and its description.
_BINDING_ENTRY: dict[BindingKind, tuple[str, dict[str, Any]]] = {
    BindingKind.UNIFORM: ('buffer', {'type': 'uniform'}),
    BindingKind.STORAGE: ('buffer', {'type': 'read-only-storage'}),
    BindingKind.STORAGE_READ_WRITE: ('buffer', {'type': 'storage'}),
    BindingKind.TEXTURE: ('texture', {'sample_type': 'float', 'view_dimension': '2d'}),
    BindingKind.TEXTURE_ARRAY: ('texture', {'sample_type': 'float', 'view_dimension': '2d-array'}),
    BindingKind.TEXTURE_CUBE_ARRAY: ('texture', {'sample_type': 'float', 'view_dimension': 'cube-array'}),
    BindingKind.TEXTURE_3D: ('texture', {'sample_type': 'float', 'view_dimension': '3d'}),
    BindingKind.TEXTURE_UNFILTERABLE: ('texture', {'sample_type': 'unfilterable-float', 'view_dimension': '2d'}),
    BindingKind.DEPTH_TEXTURE: ('texture', {'sample_type': 'depth', 'view_dimension': '2d'}),
    BindingKind.DEPTH_TEXTURE_ARRAY: ('texture', {'sample_type': 'depth', 'view_dimension': '2d-array'}),
    BindingKind.DEPTH_CUBE_ARRAY: ('texture', {'sample_type': 'depth', 'view_dimension': 'cube-array'}),
    BindingKind.SAMPLER: ('sampler', {'type': 'filtering'}),
    BindingKind.COMPARISON_SAMPLER: ('sampler', {'type': 'comparison'}),
}
#: The view of a texture each kind of texture binding reads.
_VIEW_DIMENSION = {kind: entry['view_dimension'] for kind, (key, entry) in _BINDING_ENTRY.items() if key == 'texture'}
_STAGE_NAMES = ((ShaderStages.VERTEX, 'VERTEX'), (ShaderStages.FRAGMENT, 'FRAGMENT'), (ShaderStages.COMPUTE, 'COMPUTE'))
_STAGE_FLAGS: dict[ShaderStages, int] = {}
#: The texture formats of the interface that WebGPU has no name for: it has no 3-channel formats.
_NO_FORMAT = (TextureFormat.RGB8_UNORM, TextureFormat.RGB16_FLOAT)
#: The topologies of the interface that WebGPU has none of.
_NO_TOPOLOGY = (PrimitiveTopology.LINE_LOOP, PrimitiveTopology.TRIANGLE_FAN, PrimitiveTopology.PATCH_LIST)


#: The per-stage limit on sampled textures that the lit surface's bind groups need beyond the 16 each WebGPU guarantees: the maps of a
#: material, the extension array, the shadow and environment textures, the texture layers and the projectors' pictures.  Its 13 samplers
#: fit the 16 a stage is guaranteed.
STAGE_TEXTURES = 24
GUARANTEED_STAGE_LIMIT = 16
_RAISED = {'max-sampled-textures-per-shader-stage': STAGE_TEXTURES}


def _wanted_limits(available: Mapping[str, Any]) -> dict[str, int]:
    """The limits of :data:`_RAISED` that ``available`` (an adapter's limits) allows raising, each to at most what it offers."""
    return {name: min(wanted, int(available[name])) for name, wanted in _RAISED.items()
            if int(available.get(name, 0)) > GUARANTEED_STAGE_LIMIT}


def _wgpu() -> Any:
    try:
        import wgpu
    except ImportError as err:
        raise DeviceUnavailable(
            'WebGPU needs the wgpu package, which runs on Python 3.11 or newer '
            '(pip install OpenGLContext[webgpu]): %s' % (err,)) from err
    return wgpu


#: The words that name a backend, and the ``backend_type`` values of wgpu's adapters each one covers.
_BACKEND_NAMES = {
    'vulkan': ('Vulkan',),
    'metal': ('Metal',),
    'd3d12': ('D3D12',), 'dx12': ('D3D12',), 'direct3d12': ('D3D12',),
    'opengl': ('OpenGL', 'OpenGLES'), 'gl': ('OpenGL', 'OpenGLES'), 'gles': ('OpenGL', 'OpenGLES'),
}
_GL_BACKENDS = glbackend.GL_BACKENDS
#: Parts of the device name wgpu's OpenGL backend reports for a software rasteriser, which its adapter type does not say.
_GL_SOFTWARE_NAMES = ('llvmpipe', 'softpipe', 'swrast', 'software')
_HARDWARE_KINDS = ('DiscreteGPU', 'IntegratedGPU')


def _info(adapter: Any, key: str) -> str:
    return str(adapter.info.get(key, ''))


def is_software(adapter: Any) -> bool:
    """Whether ``adapter`` is a CPU rasteriser: lavapipe, WARP, or llvmpipe reached through wgpu's OpenGL backend.

    wgpu reports an adapter type of ``Unknown`` for every adapter its OpenGL backend finds, so
    that backend's software rasterisers are told by the name Mesa gives them.
    """
    if _info(adapter, 'adapter_type') == 'CPU':
        return True
    name = _info(adapter, 'device').lower()
    return _info(adapter, 'backend_type') in _GL_BACKENDS and any(word in name for word in _GL_SOFTWARE_NAMES)


def is_hardware(adapter: Any) -> bool:
    """Whether ``adapter`` is a GPU: integrated or discrete, or any adapter of the OpenGL backend that is not software."""
    if is_software(adapter):
        return False
    return _info(adapter, 'adapter_type') in _HARDWARE_KINDS or _info(adapter, 'backend_type') in _GL_BACKENDS


def choose_adapter(
    adapters: Sequence[Any], prefer: str = '', environ: Optional[Mapping[str, str]] = None,
) -> Any:
    """The adapter to use among ``adapters``, or ``DeviceUnavailable`` naming what was asked for and what exists.

    ``prefer`` is one or more words joined by ``:``, each narrowing the choice.  ``software`` and
    ``hardware`` say what kind of adapter, ``vulkan``, ``opengl`` (also ``gl`` and ``gles``), ``metal``
    and ``d3d12`` say which wgpu backend, and any other word is text in the device name, so
    ``hardware:vulkan`` is the GPU wgpu reaches through Vulkan and ``software:opengl`` is the
    CPU rasteriser it reaches through OpenGL.  The environment's ``OPENGLCONTEXT_WEBGPU_ADAPTER``
    outranks ``prefer``, and with neither ``LIBGL_ALWAYS_SOFTWARE`` selects ``software``.  With no
    word, or ``hardware`` or ``software`` alone, a native backend's adapter comes before the
    OpenGL backend's.  A backend named alone is that backend's hardware adapter, and ``hardware`` is the default.
    """
    environ = renderoptions.environment() if environ is None else environ
    asked = (environ.get(ADAPTER_VARIABLE, '') or prefer).strip()
    if not asked and environ.get('LIBGL_ALWAYS_SOFTWARE', '').strip().lower() not in _OFF:
        asked = 'software'
    pool = sorted(adapters, key=lambda adapter: _info(adapter, 'backend_type') in _GL_BACKENDS)
    words = [part.strip().lower() for part in (asked or 'hardware').split(':')]
    if all(word in _BACKEND_NAMES for word in words):
        words.append('hardware')
    for word in words:
        if word == 'software':
            pool = [a for a in pool if is_software(a)]
        elif word == 'hardware':
            pool = [a for a in pool if is_hardware(a)]
        elif word in _BACKEND_NAMES:
            pool = [a for a in pool if _info(a, 'backend_type') in _BACKEND_NAMES[word]]
        elif word:
            pool = [a for a in pool if word in _info(a, 'device').lower()]
    if not pool:
        listed = '; '.join('%s (%s, %s)' % (a.info.get('device'), _info(a, 'adapter_type'), _info(a, 'backend_type'))
                           for a in adapters) or 'none'
        raise DeviceUnavailable(
            'no WebGPU adapter matches %r; adapters: %s.  Name software or hardware, a backend '
            '(vulkan, opengl, metal, d3d12) or text in a device name, joined by ":"' % (asked or 'hardware', listed))
    return pool[0]


def gl_layers(layers: int, cube: bool) -> int:
    """The layers to allocate for a texture of ``layers`` that wgpu's OpenGL backend reads as the dimension it is bound as.

    That backend takes the view dimension of a 2D texture from its layer count and not from the view: 1 layer is a
    2D texture, 6 is a cube and a multiple of 6 above that is a cube array.  An array of 1, 6, 12, ... layers gets
    one more, and one cube gets a second.  The layers past the ones asked for are not drawn to or read.
    """
    if not layers:
        return 0
    if cube:
        return layers + 6 if layers == 6 else layers
    return layers + 1 if layers == 1 or layers % 6 == 0 else layers


#: The wgpu usage flag of each usage this device has; the others of the interface's flags are the GL family's.
_BUFFER_USAGES = (
    (BufferUsage.VERTEX, 'VERTEX'), (BufferUsage.INDEX, 'INDEX'), (BufferUsage.UNIFORM, 'UNIFORM'),
    (BufferUsage.STORAGE, 'STORAGE'), (BufferUsage.COPY_SRC, 'COPY_SRC'), (BufferUsage.COPY_DST, 'COPY_DST'),
    (BufferUsage.INDIRECT, 'INDIRECT'))
_TEXTURE_USAGES = (
    (TextureUsage.SAMPLED, 'TEXTURE_BINDING'), (TextureUsage.RENDER, 'RENDER_ATTACHMENT'),
    (TextureUsage.COPY_SRC, 'COPY_SRC'), (TextureUsage.COPY_DST, 'COPY_DST'))
_BUFFER_FLAGS: dict[BufferUsage, int] = {}
_TEXTURE_FLAGS: dict[TextureUsage, int] = {}


def _usage_flags(usage: Any, table: Sequence[tuple[Any, str]], found: dict[Any, int], names: str, kind: str) -> int:
    """The wgpu flags of ``usage``, worked out once for each combination; ``DeviceUnavailable`` for a usage the device has no flag for."""
    flags = found.get(usage)
    if flags is None:
        usages, flags, rest = getattr(_wgpu(), names), 0, usage
        for flag, name in table:
            if flag in usage:
                flags |= getattr(usages, name)
                rest &= ~flag
        if rest:
            raise DeviceUnavailable('WebGPU has no %s usage %s' % (kind, rest.name))
        found[usage] = flags
    return flags


def _buffer_flags(usage: BufferUsage) -> int:
    return _usage_flags(usage, _BUFFER_USAGES, _BUFFER_FLAGS, 'BufferUsage', 'buffer')


def _texture_flags(usage: TextureUsage) -> int:
    return _usage_flags(usage, _TEXTURE_USAGES, _TEXTURE_FLAGS, 'TextureUsage', 'texture')


def _stage_flags(stages: ShaderStages) -> int:
    """The wgpu stage flags of ``stages``, worked out once for each combination; WebGPU has no geometry stage."""
    flags = _STAGE_FLAGS.get(stages)
    if flags is None:
        if ShaderStages.GEOMETRY in stages:
            raise DeviceUnavailable('WebGPU has no geometry stage')
        stage = _wgpu().ShaderStage
        flags = _STAGE_FLAGS[stages] = sum(getattr(stage, name) for flag, name in _STAGE_NAMES if flag in stages)
    return flags


def _views_of(bind_groups: Sequence[Sequence[BindingLayout]]) -> list[dict[int, Optional[str]]]:
    """For each group, the view dimension each texture slot reads, which a bind group is made with."""
    return [{slot.index: _VIEW_DIMENSION.get(slot.kind) for slot in group} for group in bind_groups]


def _bytes_of(data: Any) -> bytes:
    if isinstance(data, (bytes, bytearray, memoryview)):
        return bytes(data)
    return np.ascontiguousarray(data).tobytes()


class _Buffer(Buffer):
    def __init__(self, device: 'WebGPUDevice', wgpu_buffer: Any, size: int) -> None:
        self._device = device
        self.wgpu = wgpu_buffer
        self.size = size

    def write(self, data: Any, offset: int = 0) -> None:
        self._device._alive()
        payload = _bytes_of(data)
        if offset + len(payload) > self.size:
            raise ValueError('writing %d bytes at %d runs past the %d-byte buffer'
                             % (len(payload), offset, self.size))
        self._device.wgpu.queue.write_buffer(self.wgpu, offset, payload)


class _Texture(Texture):
    def __init__(self, device: 'WebGPUDevice', wgpu_texture: Any,
                 width: int, height: int, format: TextureFormat, layers: int = 0, mip_levels: int = 1,
                 cube: bool = False, depth: int = 0, usage: TextureUsage = TextureUsage.RENDER | TextureUsage.COPY_SRC) -> None:
        self._device = device
        self.wgpu = wgpu_texture
        self.width = width
        self.height = height
        self.format = format
        self.usage = usage
        self.layers = layers
        self.mip_levels = mip_levels
        self.cube = cube
        self.depth = depth
        #: What a bind group reads: the whole array where there are layers, as cubes where they are.
        if depth:
            self.view = wgpu_texture.create_view(dimension='3d')
        elif cube:
            self.view = wgpu_texture.create_view(dimension='cube-array')
        else:
            self.view = wgpu_texture.create_view(dimension='2d-array') if layers else wgpu_texture.create_view()
        self._layer_views: dict[int, Any] = {}
        self._views: dict[tuple, Any] = {}

    def layer_view(self, layer: int) -> Any:
        """A view of one layer, as a pass draws into it."""
        if not 0 <= layer < self.layers:
            raise ValueError('layer %d is not in a texture of %d layers' % (layer, self.layers))
        if layer not in self._layer_views:
            self._layer_views[layer] = self.wgpu.create_view(
                dimension='2d', base_array_layer=layer, array_layer_count=1)
        return self._layer_views[layer]

    def target_view(self, layer: int, level: int) -> Any:
        """A view of one mip level of one layer, as a pass draws into it."""
        if not 0 <= level < self.mip_levels:
            raise ValueError('mip level %d is not in a texture of %d levels' % (level, self.mip_levels))
        if not 0 <= layer < max(self.layers, 1):
            raise ValueError('layer %d is not in a texture of %d layers' % (layer, max(self.layers, 1)))
        key = ('target', layer, level)
        if key not in self._views:
            self._views[key] = self.wgpu.create_view(
                dimension='2d', base_array_layer=layer, array_layer_count=1,
                base_mip_level=level, mip_level_count=1)
        return self._views[key]

    def view_as(self, dimension: str, levels: Optional[tuple[int, int]] = None) -> Any:
        """The view a bind group reads: ``dimension`` over every layer and over ``levels`` (first, count) or all."""
        if levels is None:
            if dimension == self.view_dimension():
                return self.view
            levels = (0, self.mip_levels)
        first, count = levels
        if first < 0 or count < 1 or first + count > self.mip_levels:
            raise ValueError('mip levels %d to %d are not in a texture of %d levels'
                             % (first, first + count - 1, self.mip_levels))
        key = (dimension, first, count)
        if key not in self._views:
            self._views[key] = self.wgpu.create_view(
                dimension=dimension, base_mip_level=first, mip_level_count=count)
        return self._views[key]

    def view_dimension(self) -> str:
        """The dimension of :attr:`view`, the view of the whole texture."""
        if self.depth:
            return '3d'
        if self.cube:
            return 'cube-array'
        return '2d-array' if self.layers else '2d'

    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None:
        self._device._alive()
        array = np.ascontiguousarray(texels)
        if array.ndim != 3:
            raise ValueError('a texture takes a (height, width, channels) array, not shape %s' % (array.shape,))
        if not 0 <= level < self.mip_levels:
            raise ValueError('mip level %d is not in a texture of %d levels' % (level, self.mip_levels))
        if not 0 <= layer < max(self.layers, self.depth, 1):
            raise ValueError('layer %d is not in a texture of %d layers' % (layer, max(self.layers, self.depth, 1)))
        height, width, channels = array.shape
        pixel = self.format.texel_bytes
        level_width, level_height = max(self.width >> level, 1), max(self.height >> level, 1)
        if channels * array.dtype.itemsize != pixel or x < 0 or y < 0 \
                or x + width > level_width or y + height > level_height:
            raise ValueError('an array of shape %s written at (%d, %d) goes past the %dx%d texture '
                             'or does not match its %s texels'
                             % (array.shape, x, y, level_width, level_height, self.format.value))
        self._device.wgpu.queue.write_texture(
            {'texture': self.wgpu, 'origin': (x, y, layer), 'mip_level': level},
            array,
            {'bytes_per_row': width * pixel},
            (width, height, 1))


class _Pipeline(Pipeline):
    def __init__(self, wgpu_pipeline: Any, layouts: list[Any], views: list[dict[int, Optional[str]]],
                 constant: Optional[tuple[float, float, float, float]] = None) -> None:
        self.wgpu = wgpu_pipeline
        #: The blend colour a render pass is given with the pipeline, None where no factor of it reads one.
        self.constant = constant
        self.layouts = layouts
        #: For each group, the view dimension each of its texture slots reads, and None for a slot that is not a texture.
        self.views = views


class _ComputePass(ComputePassEncoder):
    def __init__(self, encoder: Any) -> None:
        self._pass = encoder

    def set_pipeline(self, pipeline: Pipeline) -> None:
        assert isinstance(pipeline, _Pipeline)
        self._pass.set_pipeline(pipeline.wgpu)

    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        assert isinstance(group, _BindGroupHandle)
        self._pass.set_bind_group(index, group.group, [int(o) for o in offsets])

    def dispatch(self, x: int, y: int = 1, z: int = 1) -> None:
        self._pass.dispatch_workgroups(int(x), int(y), int(z))


class _RenderPass(RenderPassEncoder):
    def __init__(self, encoder: Any) -> None:
        self._pass = encoder

    def set_pipeline(self, pipeline: Pipeline) -> None:
        assert isinstance(pipeline, _Pipeline)
        self._pass.set_pipeline(pipeline.wgpu)
        if pipeline.constant is not None:
            self._pass.set_blend_constant(pipeline.constant)

    def set_area(self, x: int, y: int, width: int, height: int) -> None:
        self.set_viewport(x, y, width, height)
        self.set_scissor(x, y, width, height)

    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        self._pass.set_viewport(float(x), float(y), float(width), float(height), 0.0, 1.0)

    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        self._pass.set_scissor_rect(int(x), int(y), int(width), int(height))

    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        assert isinstance(group, _BindGroupHandle)
        self._pass.set_bind_group(index, group.group, [int(o) for o in offsets])

    def set_vertex_buffer(self, slot: int, buffer: Buffer) -> None:
        assert isinstance(buffer, _Buffer)
        self._pass.set_vertex_buffer(slot, buffer.wgpu)

    def set_index_buffer(self, buffer: Buffer, format: IndexFormat = IndexFormat.UINT32) -> None:
        assert isinstance(buffer, _Buffer)
        self._pass.set_index_buffer(buffer.wgpu, 'uint16' if format is IndexFormat.UINT16 else 'uint32')

    def draw(self, vertex_count: int, instance_count: int = 1, first_instance: int = 0, *,
             first_vertex: int = 0) -> None:
        self._pass.draw(vertex_count, instance_count, first_vertex=first_vertex, first_instance=first_instance)

    def draw_indexed(self, index_count: int, instance_count: int = 1, first_instance: int = 0, *,
                     first_index: int = 0, base_vertex: int = 0) -> None:
        self._pass.draw_indexed(index_count, instance_count, first_index=first_index, base_vertex=base_vertex,
                                first_instance=first_instance)

    def draw_indirect(self, buffer: Buffer, offset: int = 0, indexed: bool = False) -> None:
        assert isinstance(buffer, _Buffer)
        if indexed:
            self._pass.draw_indexed_indirect(buffer.wgpu, offset)
        else:
            self._pass.draw_indirect(buffer.wgpu, offset)


def _blend_factors(blend: BlendState) -> tuple[list[str], Optional[tuple[float, float, float, float]]]:
    """WebGPU's names for the colour source and destination and the alpha source and destination of ``blend``, and the blend colour.

    A colour factor that reads the blend colour's alpha is named as one that reads its colour, the blend colour being the
    alpha four times; a state whose colour factors read both cannot be drawn.
    """
    factors = (blend.source, blend.destination, blend.alpha_source, blend.alpha_destination)
    constant = blend.constant
    colour = factors[:2]
    if any(factor in _CONSTANT_ALPHA for factor in colour):
        if any(factor in _CONSTANT_ALPHA.values() for factor in colour):
            raise DeviceUnavailable('WebGPU has no constant-alpha blend factor beside a constant-colour one')
        if constant is not None:
            constant = (constant[3],) * 4
    return [_CONSTANT_ALPHA.get(factor, factor).value for factor in factors], constant


def _dtype_of(format: TextureFormat) -> Any:
    """The NumPy type a texel of ``format`` reads as."""
    name = format.value
    if name.endswith(('unorm', 'unorm-srgb')):
        return np.uint8
    if name.endswith('16float'):
        return np.float16
    if name.endswith('uint'):
        return np.uint32
    return np.float32


def _transferred(promise: Any) -> bool:
    """Whether the GPU has finished the work behind a buffer-map ``promise``, without waiting.

    wgpu-native polls on a thread of its own and sets the promise's event from there.  A wgpu that does not
    have the event is taken to be ready, and :meth:`Readback.result` waits for it.
    """
    event = getattr(promise, '_thread_event', None)
    return True if event is None else bool(event.is_set())


class _Readback(Readback):
    """Single texels copied into a pooled staging buffer, mapped for reading once the frame is submitted."""

    def __init__(self, device: 'WebGPUDevice', buffer: Any, reads: list[tuple[TextureFormat, int]]) -> None:
        self._device = device
        self._buffer: Optional[Any] = buffer
        #: The format and texel count of each read, in the order of the copies.
        self._reads = reads
        self._promise: Optional[Any] = None
        #: Whether the frame that fills the buffer is still being recorded, and whether its reader has let go of the read meanwhile.
        self._recording = True
        self._dropped = False

    def start(self) -> None:
        """Ask for the buffer to be mapped, which the GPU does when it has finished the frame."""
        assert self._buffer is not None and self._promise is None
        self._recording = False
        if self._dropped:
            self.release()
        else:
            self._promise = self._buffer.map_async('READ')

    def abandon(self) -> None:
        """Give the buffer back: the frame that would fill it is not submitted."""
        self._recording = False
        self.release()

    def ready(self) -> bool:
        return self._buffer is None or self._dropped or (self._promise is not None and _transferred(self._promise))

    def result(self) -> list[np.ndarray]:
        buffer, promise = self._buffer, self._promise
        if buffer is None or promise is None or self._dropped:
            raise RuntimeError('the readback has no texels: it was read or released, or its frame was not submitted')
        promise.sync_wait()
        data = bytes(buffer.read_mapped())
        found, at = [], 0
        for format, count in self._reads:
            dtype = _dtype_of(format)
            found.append(np.frombuffer(data, dtype=dtype, count=count * 4 // np.dtype(dtype).itemsize, offset=at)
                         .reshape(count, -1).copy())
            at += 4 * count
        self.release()
        return found

    def release(self) -> None:
        """Give the staging buffer back.

        wgpu ends the process at the submit of a frame that uses a buffer which is destroyed or still mapped.  So the
        buffer of a frame still being recorded is kept until that frame is submitted, and one that could not be
        unmapped is dropped rather than pooled.
        """
        if self._recording:
            self._dropped = True
            return
        buffer, self._buffer = self._buffer, None
        promise, self._promise = self._promise, None
        if buffer is None:
            return
        if promise is not None and self._device.usable:
            try:
                promise.sync_wait()
                buffer.unmap()
            except Exception:  # noqa: BLE001 wgpu raises its own errors for a map the driver refused
                log.debug('unmapping a readback buffer failed', exc_info=True)
                return
        self._device.pool_readback(buffer)


class _Timer(GpuTimer):
    """Two timestamps in a query set, resolved into a buffer and copied into a staging buffer that is mapped once the frame is submitted."""

    def __init__(self, device: 'WebGPUDevice') -> None:
        wgpu = _wgpu()
        self._device = device
        self.queries = device.wgpu.create_query_set(type='timestamp', count=2)
        self._resolved = device.wgpu.create_buffer(size=16, usage=wgpu.BufferUsage.QUERY_RESOLVE | wgpu.BufferUsage.COPY_SRC)
        self._staging = self._make_staging()
        self._promise: Optional[Any] = None
        self._tag: Any = None
        #: Whether the frame being recorded resolves this timer, so that a submission starts the mapping.
        self.resolving = False

    def _make_staging(self) -> Any:
        """The buffer the two timestamps are copied into and read from."""
        wgpu = _wgpu()
        return self._device.wgpu.create_buffer(size=16, usage=wgpu.BufferUsage.MAP_READ | wgpu.BufferUsage.COPY_DST)

    @property
    def idle(self) -> bool:
        return self._promise is None and not self.resolving

    def record(self, encoder: Any, tag: Any) -> None:
        """Resolve the two timestamps and copy them out, after the passes recorded so far."""
        encoder.resolve_query_set(self.queries, 0, 2, self._resolved, 0)
        encoder.copy_buffer_to_buffer(self._resolved, 0, self._staging, 0, 16)
        self._tag = tag
        self.resolving = True

    def cancel(self) -> None:
        """Forget the resolve of a frame that was not submitted, so that the timer measures the next one."""
        self.resolving = False

    def start(self) -> None:
        """Ask for the staging buffer to be mapped, which the GPU does when it has finished the frame."""
        self.resolving = False
        self._promise = self._staging.map_async('READ')

    def poll(self) -> None:
        if self._promise is not None and _transferred(self._promise):
            self._collect()

    def wait(self) -> None:
        if self._promise is not None:
            self._collect()

    def _collect(self) -> None:
        promise, self._promise = self._promise, None
        assert promise is not None
        try:
            promise.sync_wait()
            begin, end = np.frombuffer(bytes(self._staging.read_mapped()), dtype=np.uint64, count=2)
            self._staging.unmap()
        except Exception:  # noqa: BLE001 wgpu raises its own errors for a map the driver refused
            log.debug('mapping the buffer of a GPU timer failed', exc_info=True)
            # The buffer may still be mapped, and wgpu ends the process at the submit of a frame that copies into one.
            if self._device.usable:
                self._staging = self._make_staging()
            return
        if end >= begin:
            self.milliseconds = float(end - begin) * self._device.timestamp_period * 1e-6
            self.reading += 1
            self.tag = self._tag


class _Frame(Frame):
    def __init__(self, device: 'WebGPUDevice') -> None:
        self._device = device
        self.encoder = device.wgpu.create_command_encoder()
        self.commands: Optional[Any] = None
        #: The reads this frame copies out, which the device starts mapping once it is submitted.
        self.readbacks: list[_Readback] = []
        #: The timers this frame resolves, whose mapping the device starts once it is submitted.
        self.timers: list[_Timer] = []

    def abandon(self) -> None:
        for timer in self.timers:
            timer.cancel()
        for readback in self.readbacks:
            readback.abandon()
        self.timers, self.readbacks = [], []

    @contextmanager
    def compute_pass(self, writes: Sequence[Texture] = ()) -> Iterator[ComputePassEncoder]:
        encoder = self.encoder.begin_compute_pass()
        try:
            yield _ComputePass(encoder)
        finally:
            encoder.end()

    def stamp(self, timer: GpuTimer, index: int) -> None:
        """An empty pass on a texel of the device's own, which writes its end timestamp: the GPU reaches it after the passes recorded before it."""
        assert isinstance(timer, _Timer)
        target = self._device.stamp_target()
        encoder = self.encoder.begin_render_pass(
            color_attachments=[{'view': target.view, 'store_op': 'discard', 'load_op': 'load'}],
            timestamp_writes={'query_set': timer.queries, 'end_of_pass_write_index': index})
        encoder.end()

    def resolve(self, timer: GpuTimer, tag: Any = None) -> None:
        assert isinstance(timer, _Timer)
        timer.record(self.encoder, tag)
        self.timers.append(timer)

    def read_texels(self, reads: Sequence[tuple[Texture, Sequence[tuple[int, int]]]]) -> Readback:
        self._device._alive()
        total = sum(4 * len(points) for _texture, points in reads)
        buffer = self._device.take_readback(max(total, 4))
        at = 0
        described: list[tuple[TextureFormat, int]] = []
        for texture, points in reads:
            assert isinstance(texture, _Texture)
            if texture.format.texel_bytes != 4:
                raise ValueError('a texel of %s is not 4 bytes, which a readback takes' % (texture.format.value,))
            for x, y in points:
                if not (0 <= x < texture.width and 0 <= y < texture.height):
                    raise ValueError('the texel (%d, %d) is not in a %dx%d texture' % (x, y, texture.width, texture.height))
                self.encoder.copy_texture_to_buffer(
                    {'texture': texture.wgpu, 'origin': (x, y, 0), 'mip_level': 0},
                    {'buffer': buffer, 'offset': at, 'bytes_per_row': 256},
                    (1, 1, 1))
                at += 4
            described.append((texture.format, len(points)))
        found = _Readback(self._device, buffer, described)
        self.readbacks.append(found)
        return found

    def copy_buffer(self, source: Buffer, destination: Buffer, size: int, source_offset: int = 0,
                    destination_offset: int = 0) -> None:
        assert isinstance(source, _Buffer) and isinstance(destination, _Buffer)
        for buffer, offset in ((source, source_offset), (destination, destination_offset)):
            if offset < 0 or offset % 4 or offset + size > buffer.size:
                raise ValueError('a %d byte copy at %d is outside the %d byte buffer or off a multiple of 4'
                                 % (size, offset, buffer.size))
        if size % 4:
            raise ValueError('a buffer copy is a multiple of 4 bytes, not %d' % (size,))
        self.encoder.copy_buffer_to_buffer(source.wgpu, source_offset, destination.wgpu, destination_offset, size)

    def copy_texture(self, source: Texture, destination: Texture, width: int, height: int,
                     source_origin: tuple[int, int] = (0, 0), destination_origin: tuple[int, int] = (0, 0),
                     source_level: int = 0, destination_level: int = 0) -> None:
        assert isinstance(source, _Texture) and isinstance(destination, _Texture)
        if source.format != destination.format:
            raise ValueError('a copy needs the same format: %s to %s' % (source.format.value, destination.format.value))
        for texture, (x, y), level in ((source, source_origin, source_level), (destination, destination_origin, destination_level)):
            if x < 0 or y < 0 or x + width > max(texture.width >> level, 1) or y + height > max(texture.height >> level, 1):
                raise ValueError('a %dx%d copy at (%d, %d) is outside the %dx%d level'
                                 % (width, height, x, y, max(texture.width >> level, 1), max(texture.height >> level, 1)))
        self.encoder.copy_texture_to_texture(
            {'texture': source.wgpu, 'origin': (*source_origin, 0), 'mip_level': source_level},
            {'texture': destination.wgpu, 'origin': (*destination_origin, 0), 'mip_level': destination_level},
            (width, height, 1))

    @contextmanager
    def render_pass(
        self, color: Optional[Texture], depth: Optional[Texture] = None,
        clear: Optional[Sequence[float]] = (0.0, 0.0, 0.0, 1.0), depth_layer: int = 0,
        color_layer: int = 0, color_level: int = 0, keep_depth: bool = False,
        extra_colors: Sequence[Texture] = (), extra_clears: Sequence[Optional[Sequence[float]]] = (),
        depth_clear: float = 1.0, depth_read_only: bool = False,
    ) -> Iterator[RenderPassEncoder]:
        if color is None and depth is None:
            raise ValueError('a render pass needs a colour or a depth target')
        attachments: list[dict[str, Any]] = []
        if color is not None:
            assert isinstance(color, _Texture)
            attachment: dict[str, Any] = {
                'view': color.target_view(color_layer, color_level) if (color.layers or color.mip_levels > 1)
                else color.view,
                'store_op': 'store',
                'load_op': 'load' if clear is None else 'clear',
            }
            if clear is not None:
                attachment['clear_value'] = tuple(float(v) for v in clear)
            attachments.append(attachment)
            for index, extra in enumerate(extra_colors):
                assert isinstance(extra, _Texture)
                entry = {**attachment, 'view': extra.view}
                if index < len(extra_clears):
                    own = extra_clears[index]
                    entry['load_op'] = 'load' if own is None else 'clear'
                    if own is not None:
                        entry['clear_value'] = tuple(float(v) for v in own)
                attachments.append(entry)
        depth_attachment = None
        if depth is not None:
            assert isinstance(depth, _Texture)
            view = depth.layer_view(depth_layer) if depth.layers else depth.view
            if depth_read_only:
                depth_attachment = {'view': view, 'depth_read_only': True}
            else:
                depth_attachment = {
                    'view': view, 'depth_clear_value': float(depth_clear),
                    'depth_load_op': 'load' if keep_depth else 'clear', 'depth_store_op': 'store',
                }
        encoder = self.encoder.begin_render_pass(
            color_attachments=attachments, depth_stencil_attachment=depth_attachment)
        try:
            yield _RenderPass(encoder)
        finally:
            encoder.end()


def wgpu_requirement() -> str:
    """The requirement on ``wgpu`` of this package's ``webgpu`` extra, as its metadata gives it; ``wgpu`` where it gives none."""
    try:
        for requirement in importlib.metadata.requires('OpenGLContext') or ():
            name, _, condition = requirement.partition(';')
            if name.strip().lower().startswith('wgpu') and 'webgpu' in condition:
                return name.strip()
    except importlib.metadata.PackageNotFoundError:
        log.debug('the metadata of OpenGLContext is not installed')
    return 'wgpu'


def require_attributes(thing: Any, names: Sequence[str], what: str) -> None:
    """``DeviceUnavailable`` naming the attributes of ``thing`` that wgpu-py does not have, and the requirement that names a wgpu that does.

    wgpu-py has no public call for a few things the device needs (whether a buffer map has finished, the formats a
    surface offers), which are read from the names its classes use inside.  A wgpu that renamed one is refused
    here, so the device does not wait on a promise that nothing signals.  ``what`` says what ``thing`` is.
    """
    missing = [name for name in names if not hasattr(thing, name)]
    if missing:
        wgpu = _wgpu()
        raise DeviceUnavailable(
            'wgpu %s has no %s on %s, which WebGPU here reads; install %s (the webgpu extra)'
            % (getattr(wgpu, '__version__', '?'), ', '.join(missing), what, wgpu_requirement()))


def _queue_period(queue: Any) -> Optional[float]:
    """Nanoseconds a timestamp tick of ``queue`` is; None where this wgpu has no way to ask."""
    try:
        from wgpu.backends.wgpu_native._api import libf  # noqa: PLC0415 kept with its use

        return float(libf.wgpuQueueGetTimestampPeriod(queue._internal)) or 1.0
    except (ImportError, AttributeError):
        log.debug('the timestamp period of the queue could not be read', exc_info=True)
        return None


def _check_buffer_map(device: Any) -> None:
    """Map a small buffer of the wgpu ``device``, which shows whether its promises have the event the readbacks poll."""
    wgpu = _wgpu()
    buffer = device.create_buffer(size=4, usage=wgpu.BufferUsage.MAP_READ | wgpu.BufferUsage.COPY_DST)
    promise = buffer.map_async('READ')
    try:
        require_attributes(promise, ('_thread_event',), 'a buffer map promise')
    finally:
        promise.sync_wait()
        buffer.unmap()
        buffer.destroy()


#: The devices that are open, which a loss reported in wgpu's log is told to.
_OPEN: 'weakref.WeakSet[WebGPUDevice]' = weakref.WeakSet()
_OPEN_LOCK = threading.Lock()
#: The wgpu devices this process has made, until each is collected.
_MADE: 'weakref.WeakSet[Any]' = weakref.WeakSet()


def held_devices() -> int:
    """The wgpu devices of this process that still hold the driver's device, and its memory.

    A device closed by :meth:`WebGPUDevice.close` holds none, whether or not its Python object has been collected yet.
    """
    with _OPEN_LOCK:
        made = list(_MADE)
    # wgpu-py keeps the driver's handle in ``_internal`` until the device is released.
    return sum(1 for device in made if getattr(device, '_internal', None) is not None)
#: What a device says was the reason where the log gave none.
_UNSAID = 'the driver reported the device lost'
_LOST_PREFIX = 'The WGPU device was lost ('
#: DXGI_ERROR_DEVICE_REMOVED as wgpu logs it from the call that fails.  Direct3D 12 removes a device without the two loss records.
_D3D12_REMOVED = '(0x887A0005)'
_WATCH: list['_LossWatch'] = []


def loss_advice(backend: str, software: bool) -> str:
    """What to add to the reason a device on this kind of adapter was lost: how to draw where it was not, or nothing."""
    if backend != 'D3D12' or not software:
        return ''
    return ('; this is WARP, the software rasteriser of Windows, whose release in Windows 10 (10.0.19041) removes the device '
            'on the engine\'s lit shader: the Microsoft.Direct3D.WARP package draws it, as does a hardware adapter')


class _LossWatch(logging.Handler):
    """Reads wgpu's log for the loss of a device, which wgpu-py reports in no other way.

    wgpu-py's native backend logs ``DEVICE LOST!`` on its ``wgpu`` logger and then a record that holds the reason and the
    driver's message, from the thread that reached the driver.  Neither record names the device, so each open device is
    made a suspect with the reason and finds out for itself: a call on a lost device raises ``Parent device is lost``, and
    the device makes one small call the first time it is used after the report (:meth:`WebGPUDevice._verify`).  The device
    that was lost is the one that raises; the others go on.
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = record.getMessage()
        except Exception:  # noqa: BLE001 a record that cannot be formatted is not about a device
            return
        if text == 'DEVICE LOST!':
            reason = _UNSAID
        elif _D3D12_REMOVED in text:
            reason = text.strip()
        elif text.startswith(_LOST_PREFIX):
            kind, _, message = text[len(_LOST_PREFIX):].partition('):')
            reason = '%s: %s' % (kind, message.strip()) if message.strip() else kind
        else:
            return
        with _OPEN_LOCK:
            devices = list(_OPEN)
        for device in devices:
            device.suspect(reason)


def _watch_for_loss() -> None:
    """Put the loss watch on wgpu's logger, once."""
    with _OPEN_LOCK:
        if not _WATCH:
            _WATCH.append(_LossWatch())
            logging.getLogger('wgpu').addHandler(_WATCH[0])


def _constants_of(program: Program, constants: Mapping[str, float]) -> dict[str, float]:
    """``constants`` as wgpu takes them: by name, or by number for a program whose constants are numbered."""
    if not program.description.constant_ids:
        return dict(constants)
    return {str(number): value for number, value, _kind in program.description.numbered(constants)}


class WebGPUDevice(Device):
    """A wgpu device and its queue."""

    api = 'webgpu'

    def __init__(self, adapter: Any) -> None:
        self.adapter = adapter
        info = adapter.info
        self.description = '%s (%s, %s)' % (
            info.get('device'), info.get('adapter_type'), info.get('backend_type'))
        self.software = is_software(adapter)
        self._loss_advice = loss_advice(_info(adapter, 'backend_type'), self.software)
        #: Whether the device has timestamp queries and a queue that gives their period, which a GpuTimer needs.
        self.timestamps = 'timestamp-query' in adapter.features
        try:
            self.wgpu: Any = adapter.request_device_sync(
                required_limits=_wanted_limits(adapter.limits), required_features=['timestamp-query'] if self.timestamps else [])
        except Exception as err:  # noqa: BLE001 wgpu raises its own errors for an adapter that makes no device
            raise DeviceUnavailable('%s gives no device: %s' % (self.description, err)) from err
        self._stamp_target: Optional[_Texture] = None
        self._timestamp_period = 1.0
        if self.timestamps:
            period = _queue_period(self.wgpu.queue)
            if period is None:
                log.warning('%s has timestamp queries and this wgpu does not give the queue\'s period, which times them; '
                            'GPU timers are off (install %s)', self.description, wgpu_requirement())
                self.timestamps = False
            else:
                self._timestamp_period = period
        try:
            _check_buffer_map(self.wgpu)
        except BaseException:
            self.wgpu.destroy()
            raise
        self.uniform_alignment = int(self.wgpu.limits['min-uniform-buffer-offset-alignment'])
        self.storage_limit = int(self.wgpu.limits['max-storage-buffer-binding-size'])
        self.storage_stage_limit = int(self.wgpu.limits['max-storage-buffers-per-shader-stage'])
        self.texture_stage_limit = int(self.wgpu.limits['max-sampled-textures-per-shader-stage'])
        #: Whether wgpu reaches the GPU through its OpenGL backend, which reads a texture's view dimension from its layer count and cannot read a depth texture texel by texel.
        self.opengl = _info(adapter, 'backend_type') in _GL_BACKENDS
        self.depth_texel_reads = not self.opengl
        self._open = True
        self._lost: Optional[str] = None
        #: The reason a loss was reported in wgpu's log, until this device has found out whether it is the one that was lost.
        self._suspect: Optional[str] = None
        #: Whether :meth:`_alive` has anything to say: the device is closed, lost or a suspect.
        self._blocked = False
        _watch_for_loss()
        with _OPEN_LOCK:
            _OPEN.add(self)
            _MADE.add(self.wgpu)
        #: The shader modules made so far, by source: a module holds every entry point, so pipelines of one source share one.
        self._modules: dict[str, Any] = {}
        self._renderable: dict[TextureFormat, bool] = {}
        self._readback_pool: list[Any] = []
        log.info('WebGPU device on %s', self.description)

    @classmethod
    def create(cls, prefer: str = '', environ: Optional[Mapping[str, str]] = None, canvas: Any = None) -> 'WebGPUDevice':
        """A device on the adapter :func:`choose_adapter` picks; with a window's ``canvas``, one that can present to it.

        :class:`~OpenGLContext.renderapi.webgpu.presentable.NotPresentable` (a ``DeviceUnavailable``) where the adapter
        cannot present to the canvas's surface: wgpu aborts the process if a surface is configured for one.
        """
        wgpu = _wgpu()
        try:
            adapters = glbackend.enumerate_adapters(wgpu)
        except Exception as err:  # noqa: BLE001 wgpu raises its own errors for a missing loader or driver
            raise DeviceUnavailable('wgpu found no adapters: %s' % (err,)) from err
        adapter = choose_adapter(adapters, prefer, environ)
        if _info(adapter, 'backend_type') in _GL_BACKENDS and glbackend.glx_is_current():
            raise DeviceUnavailable(
                "wgpu's OpenGL backend cannot run on a thread with a GLX context current, and %s is its adapter; "
                'install a Vulkan driver, or make the device with no GLX context current' % (_info(adapter, 'device'),))
        if canvas is not None:
            from OpenGLContext.renderapi.webgpu.presentable import require_presentable
            require_presentable(adapter, adapters, canvas)
        return cls(adapter)

    def can_render_to(self, format: TextureFormat) -> bool:
        """Whether a texture of ``format`` can be a colour target and be sampled, found by making one: the adapter's driver determines it."""
        if format not in self._renderable:
            try:
                self.create_texture(1, 1, format, TextureUsage.RENDER | TextureUsage.SAMPLED)
            except Exception as err:  # noqa: BLE001 wgpu raises its own validation error types for a format the driver cannot render to
                log.debug('%s cannot render to %s: %s', self.description, format.value, err)
                self._renderable[format] = False
            else:
                self._renderable[format] = True
        return self._renderable[format]

    def _alive(self) -> None:
        if self._blocked:
            self._refuse()

    def _refuse(self) -> None:
        """Raise :class:`~OpenGLContext.render.device.DeviceClosed` for a device that is closed or lost, after a suspect has found out which."""
        if self._suspect is not None:
            self._verify()
        if not self._open:
            raise DeviceClosed('the WebGPU device %s has been closed' % (self.description,))
        if self._lost is not None:
            raise DeviceClosed('the WebGPU device %s was lost: %s%s' % (self.description, self._lost, self._loss_advice))
        self._blocked = self._suspect is not None

    @property
    def lost(self) -> Optional[str]:
        """Why the driver took the device away, or None while it is usable; a device that was reported lost is asked first."""
        if self._suspect is not None:
            self._verify()
        return self._lost

    def suspect(self, reason: str) -> None:
        """Record that wgpu's log reported a loss, which may be this device's; the next use asks the device.

        The reason of the first report is kept unless a later one says more than the generic one.  A device that was closed
        stays as it was.
        """
        if self._open and self._lost is None and (self._suspect is None or self._suspect == _UNSAID):
            self._suspect = reason
            self._blocked = True

    def _verify(self) -> None:
        """Find out whether the loss that was reported is this device's by making a small buffer, which a lost device refuses."""
        reason, self._suspect = self._suspect, None
        if reason is None or not self._open or self._lost is not None:
            return
        try:
            probe = self.wgpu.create_buffer(size=4, usage=_wgpu().BufferUsage.COPY_DST)
        except Exception as err:  # noqa: BLE001 wgpu raises its own validation error types, which say the device is lost
            if 'device is lost' in str(err).lower():
                self.note_lost(reason)
            else:
                log.debug('the check of %s after a reported loss failed otherwise', self.description, exc_info=True)
            return
        probe.destroy()

    def note_lost(self, reason: str) -> None:
        """Record that the driver took this device away; every call on it then raises :class:`~OpenGLContext.render.device.DeviceClosed`.

        A device that was closed stays as it was.
        """
        if self._open and self._lost is None:
            self._lost = reason
            self._suspect = None
            self._blocked = True
            log.warning('the WebGPU device %s was lost: %s%s', self.description, reason, self._loss_advice)

    def _noting_loss(self, err: Exception) -> None:
        """Record a loss that an error of wgpu says, where the log did not."""
        text = str(err)
        if 'device is lost' in text.lower():
            self.note_lost(next((line.strip() for line in text.splitlines() if 'lost' in line.lower()), text))

    # -- resources ----------------------------------------------------------
    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None) -> Buffer:
        self._alive()
        flags = _buffer_flags(usage)
        wgpu = _wgpu()
        if data is not None:
            payload = _bytes_of(data)
            padded = len(payload) + (-len(payload)) % 4
            buffer = self.wgpu.create_buffer(size=padded, usage=flags | wgpu.BufferUsage.COPY_DST)
            self.wgpu.queue.write_buffer(buffer, 0, payload + b'\0' * (padded - len(payload)))
            return _Buffer(self, buffer, len(payload))
        size = size + (-size) % 4
        return _Buffer(self, self.wgpu.create_buffer(size=size, usage=flags | wgpu.BufferUsage.COPY_DST), size)

    def create_texture(self, width: int, height: int, format: TextureFormat, usage: TextureUsage,
                       layers: int = 0, mip_levels: int = 1, cube: bool = False, depth: int = 0) -> Texture:
        self._alive()
        if cube and (layers < 6 or layers % 6):
            raise ValueError('a texture of cubes has a multiple of 6 layers, not %d' % (layers,))
        if depth and (layers or cube or mip_levels != 1):
            raise ValueError('a 3D texture has one mip level and no layers')
        flags = _texture_flags(usage)
        if format in _NO_FORMAT:
            raise DeviceUnavailable('WebGPU has no %s texture format' % (format.value,))
        if not 1 <= mip_levels <= max(width, height).bit_length():
            raise ValueError('%d mip levels do not fit a %dx%d texture' % (mip_levels, width, height))
        allocated = gl_layers(layers, cube) if self.opengl else layers
        texture = self.wgpu.create_texture(size=(width, height, max(allocated, depth, 1)), format=format.value, usage=flags,
                                           mip_level_count=mip_levels, dimension='3d' if depth else '2d')
        return _Texture(self, texture, width, height, format, layers, mip_levels, cube, depth, usage)

    def create_sampler(self, filter: str = 'linear', wrap: str = 'repeat',
                       compare: Optional[str] = None, *, min_filter: Optional[str] = None,
                       mipmap: Optional[str] = None, wrap_t: Optional[str] = None,
                       mip_levels: Optional[int] = None, wrap_r: Optional[str] = None) -> Sampler:
        self._alive()
        for name, value in (('filter', filter), ('min_filter', min_filter or filter), ('mipmap', mipmap or filter)):
            if value not in ('nearest', 'linear'):
                raise ValueError("%s %r is not 'nearest' or 'linear'" % (name, value))
        for value in (wrap, wrap_t or wrap, wrap_r or wrap):
            if value not in _WRAP:
                raise ValueError('wrap %r is not one of %s' % (value, ', '.join(map(repr, _WRAP))))
        extra: dict[str, Any] = {} if compare is None else {'compare': compare}
        if mip_levels is not None:
            if mip_levels < 1:
                raise ValueError('a sampler reads at least one mip level, not %d' % (mip_levels,))
            extra['lod_max_clamp'] = float(mip_levels - 1)
        made = _SamplerHandle(self.wgpu.create_sampler(
            mag_filter=filter, min_filter=min_filter or filter, mipmap_filter=mipmap or filter,
            address_mode_u=_WRAP[wrap], address_mode_v=_WRAP[wrap_t or wrap],
            address_mode_w=_WRAP[wrap_r or wrap], **extra))
        return made

    def _group_layouts(self, bind_groups: Sequence[Sequence[BindingLayout]]) -> list[Any]:
        """The device's bind group layouts for the slots of each group."""
        group_layouts = []
        for group in bind_groups:
            entries = []
            for slot in group:
                if slot.kind not in _BINDING_ENTRY:
                    raise DeviceUnavailable('WebGPU has no %s binding' % (slot.kind.value,))
                key, description = _BINDING_ENTRY[slot.kind]
                entry: dict[str, Any] = {'binding': slot.index, 'visibility': _stage_flags(slot.visibility),
                                         key: dict(description)}
                if slot.kind is BindingKind.UNIFORM:
                    entry[key]['has_dynamic_offset'] = slot.dynamic
                entries.append(entry)
            group_layouts.append(self.wgpu.create_bind_group_layout(entries=entries))
        return group_layouts

    def shader_module(self, code: str, label: str = '') -> Any:
        """The module of the WGSL ``code``, made the first time the device is asked for it.

        Parsing and validating the lit surface's 2,600 lines takes milliseconds, and a pipeline of each
        variant would repeat it.  A source that does not compile is not kept.
        """
        module = self._modules.get(code)
        if module is None:
            module = self._modules[code] = self.wgpu.create_shader_module(code=code, label=label)
        return module

    def _stage(self, program: Program, stage: ShaderStage) -> Optional[tuple[Any, str]]:
        """The module and the entry point of ``stage`` of ``program``, or None where the program has no such stage."""
        found = program.description.stage(stage)
        if found is None:
            return None
        if found.spirv:
            raise DeviceUnavailable('a WebGPU stage is WGSL text, not SPIR-V')
        return self.shader_module(found.text, program.description.label), found.entry

    def create_compute_pipeline(self, description: ComputePipelineDescription) -> Pipeline:
        self._alive()
        stage = self._stage(description.program, ShaderStage.COMPUTE)
        assert stage is not None
        module, entry = stage
        group_layouts = self._group_layouts(description.bind_groups)
        compute: dict[str, Any] = {'module': module, 'entry_point': entry}
        if description.constants:
            compute['constants'] = _constants_of(description.program, description.constants)
        pipeline = self.wgpu.create_compute_pipeline(
            layout=self.wgpu.create_pipeline_layout(bind_group_layouts=group_layouts), compute=compute)
        return _Pipeline(pipeline, group_layouts, _views_of(description.bind_groups))

    def create_pipeline(self, description: PipelineDescription) -> Pipeline:
        self._alive()
        if description.topology in _NO_TOPOLOGY:
            raise DeviceUnavailable('WebGPU has no %s topology' % (description.topology.value,))
        if description.samples != 1:
            raise DeviceUnavailable('this WebGPU device draws one sample a pixel, not %d' % (description.samples,))
        program = description.program
        for unsupported in (ShaderStage.GEOMETRY, ShaderStage.TESS_CONTROL, ShaderStage.TESS_EVALUATION, ShaderStage.COMPUTE):
            if program.description.stage(unsupported) is not None:
                raise DeviceUnavailable('a WebGPU draw has a vertex and a fragment stage, not %s' % (unsupported.value,))
        shading = self._stage(program, ShaderStage.VERTEX)
        if shading is None:
            raise ValueError('a pipeline needs a program with a vertex stage')
        module, vertex_entry = shading
        fragment_stage = self._stage(program, ShaderStage.FRAGMENT)
        group_layouts = self._group_layouts(description.bind_groups)
        layout = self.wgpu.create_pipeline_layout(bind_group_layouts=group_layouts)
        buffers = [
            {
                'array_stride': vertex_layout.stride,
                'step_mode': vertex_layout.step.value,
                'attributes': [
                    {'format': a.format.value, 'offset': a.offset, 'shader_location': a.location}
                    for a in vertex_layout.attributes
                ],
            }
            for vertex_layout in description.vertex_layouts
        ]
        targets: list[dict[str, Any]] = [{'format': name.value} for name in description.color_formats]
        constant = None
        if description.blend is not None:
            blend = description.blend
            names, constant = _blend_factors(blend)
            for target in targets:
                target['blend'] = {
                    'color': {'src_factor': names[0], 'dst_factor': names[1], 'operation': blend.operation.value},
                    'alpha': {'src_factor': names[2], 'dst_factor': names[3], 'operation': blend.alpha_operation.value},
                }
        depth_stencil = None
        if description.depth_format is not None:
            state = description.depth or DepthState(write=False, compare=CompareFunction.ALWAYS)
            if state.bias != int(state.bias):
                raise DeviceUnavailable('WebGPU offsets depth by a whole number of steps, not %r' % (state.bias,))
            depth_stencil = {
                'format': description.depth_format.value,
                'depth_write_enabled': state.write,
                'depth_compare': state.compare.value,
                'depth_bias': int(state.bias),
                'depth_bias_slope_scale': state.slope_bias,
            }
        vertex: dict[str, Any] = {'module': module, 'entry_point': vertex_entry, 'buffers': buffers}
        if description.constants:
            vertex['constants'] = _constants_of(description.program, description.constants)
        fragment = None
        if fragment_stage is not None:
            # A fragment stage that only discards has no colour target.
            fragment = {'module': fragment_stage[0], 'entry_point': fragment_stage[1], 'targets': targets}
            if description.constants:
                fragment['constants'] = _constants_of(description.program, description.constants)
        pipeline = self.wgpu.create_render_pipeline(
            layout=layout,
            vertex=vertex,
            primitive={'topology': description.topology.value, 'cull_mode': description.cull.value,
                       'front_face': description.front_face.value},
            depth_stencil=depth_stencil,
            multisample={'count': 1},
            fragment=fragment,
        )
        return _Pipeline(pipeline, group_layouts, _views_of(description.bind_groups), constant)

    def create_bind_group(self, pipeline: Pipeline, index: int, entries: Sequence[Any]) -> BindGroup:
        self._alive()
        assert isinstance(pipeline, _Pipeline)
        made = []
        for entry in entries:
            if isinstance(entry, BufferBinding):
                buffer = entry.buffer
                assert isinstance(buffer, _Buffer)
                made.append({'binding': entry.index,
                             'resource': {'buffer': buffer.wgpu, 'offset': 0,
                                          'size': entry.size or buffer.wgpu.size}})
            elif isinstance(entry, TextureBinding):
                texture = entry.texture
                assert isinstance(texture, _Texture)
                dimension = pipeline.views[index].get(entry.index, '2d')
                made.append({'binding': entry.index,
                             'resource': texture.view_as(dimension or texture.view_dimension(), entry.levels)})
            elif isinstance(entry, SamplerBinding):
                sampler = entry.sampler
                assert isinstance(sampler, _SamplerHandle)
                made.append({'binding': entry.index, 'resource': sampler.wgpu})
            else:
                raise TypeError('%r is not a binding' % (entry,))
        return _BindGroupHandle(self.wgpu.create_bind_group(layout=pipeline.layouts[index], entries=made),
                                tuple(entry.texture for entry in entries if isinstance(entry, TextureBinding)))

    # -- frames ---------------------------------------------------------------
    def begin_frame(self) -> Frame:
        self._alive()
        try:
            return _Frame(self)
        except Exception as err:
            self._noting_loss(err)
            raise

    def submit(self, frame: Frame, *, counted: bool = True) -> None:
        self._alive()
        assert isinstance(frame, _Frame)
        try:
            self.wgpu.queue.submit([frame.encoder.finish()])
        except Exception as err:
            self._noting_loss(err)
            # Nothing was submitted, so no timer is resolving and no staging buffer is being filled.
            for timer in frame.timers:
                timer.cancel()
            for readback in frame.readbacks:
                readback.abandon()
            frame.timers, frame.readbacks = [], []
            raise
        for readback in frame.readbacks:
            readback.start()
        frame.readbacks = []
        for timer in frame.timers:
            timer.start()
        frame.timers = []

    def wrap_texture(self, texture: Any, width: int, height: int, format: TextureFormat) -> Texture:
        """A texture some other object owns (a surface's) as a render target of this device.

        The wrapper does not own the texture: it is used for the one frame it was acquired for.
        """
        self._alive()
        return _Texture(self, texture, width, height, format)

    def take_readback(self, size: int) -> Any:
        """A staging buffer of at least ``size`` bytes for a readback: one given back to the pool, or a new one."""
        for index, held in enumerate(self._readback_pool):
            if held.size >= size:
                return self._readback_pool.pop(index)
        wgpu = _wgpu()
        return self.wgpu.create_buffer(
            size=max(size + (-size) % 4, 256), usage=wgpu.BufferUsage.MAP_READ | wgpu.BufferUsage.COPY_DST)

    @property
    def timestamp_period(self) -> float:
        """Nanoseconds a timestamp tick is, as the queue says it."""
        return self._timestamp_period

    def stamp_target(self) -> '_Texture':
        """The one texel an empty pass that writes a timestamp has as its attachment."""
        if self._stamp_target is None:
            made = self.create_texture(1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
            assert isinstance(made, _Texture)
            self._stamp_target = made
        return self._stamp_target

    def create_timer(self) -> Optional[GpuTimer]:
        self._alive()
        return _Timer(self) if self.timestamps else None

    @property
    def usable(self) -> bool:
        """Whether the device is open and has not been lost, which is where a wait on one of its promises returns."""
        return self._open and self.lost is None

    def pool_readback(self, buffer: Any) -> None:
        """Keep an unmapped staging buffer for the next readback; the pool holds a few."""
        if not self.usable or len(self._readback_pool) >= 8:
            try:
                buffer.destroy()
            except Exception:  # noqa: BLE001 a buffer of a lost device has nothing to destroy
                log.debug('destroying a readback buffer failed', exc_info=True)
            return
        self._readback_pool.append(buffer)

    def read_texture(self, texture: Texture, layer: int = 0, level: int = 0,
                     region: Optional[tuple[int, int, int, int]] = None) -> np.ndarray:
        self._alive()
        assert isinstance(texture, _Texture)
        if not 0 <= level < texture.mip_levels:
            raise ValueError('mip level %d is not in a texture of %d levels' % (level, texture.mip_levels))
        if not 0 <= layer < max(texture.layers, 1):
            raise ValueError('layer %d is not in a texture of %d layers' % (layer, max(texture.layers, 1)))
        pixel = texture.format.texel_bytes
        level_width, level_height = max(texture.width >> level, 1), max(texture.height >> level, 1)
        x, y, width, height = (0, 0, level_width, level_height) if region is None else region
        if x < 0 or y < 0 or width < 1 or height < 1 or x + width > level_width or y + height > level_height:
            raise ValueError('the region %s is not inside the %dx%d level' % ((x, y, width, height), level_width, level_height))
        data = self.wgpu.queue.read_texture(
            {'texture': texture.wgpu, 'mip_level': level, 'origin': (x, y, layer)},
            {'bytes_per_row': width * pixel}, (width, height, 1))
        dtype = _dtype_of(texture.format)
        flat = np.frombuffer(data, dtype=dtype)
        shaped = flat.reshape(height, width, -1)
        return shaped.astype(np.float32) if dtype is np.float16 else shaped.copy()

    def close(self) -> None:
        if not self._open:
            return
        self._open = False
        self._blocked = True
        with _OPEN_LOCK:
            _OPEN.discard(self)
        self.release_kept()
        self._modules.clear()
        pool, self._readback_pool = self._readback_pool, []
        for held in pool:
            try:
                held.destroy()
            except Exception:  # noqa: BLE001 a buffer of a lost device has nothing to destroy
                log.debug('destroying a readback buffer failed', exc_info=True)
        try:
            self.wgpu.destroy()
        except Exception:  # noqa: BLE001 a device that is already lost has nothing left to destroy
            log.debug('destroying the WebGPU device failed', exc_info=True)
        self._release_native()

    def _release_native(self) -> None:
        """Give the driver the device and its queue back now.

        wgpu-py's device and its queue refer to each other, so the last reference to a closed device frees neither: they
        wait for a collection of the oldest generation, holding the device's memory (some 200 MB on a discrete GPU) until
        then. ``_release`` is the call their finalisers make; it drops the queue, ends the cycle, and does nothing a second
        time.
        """
        release = getattr(self.wgpu, '_release', None)
        if release is None:
            return
        try:
            release()
        except Exception:  # noqa: BLE001 a device the driver already let go of has nothing to release
            log.debug('releasing the WebGPU device failed', exc_info=True)


class _SamplerHandle(Sampler):
    def __init__(self, sampler: Any) -> None:
        self.wgpu = sampler


class _BindGroupHandle(BindGroup):
    """The wgpu bind group, which the pass hands to ``set_bind_group`` as it is."""

    def __init__(self, group: Any, shown: tuple[Texture, ...] = ()) -> None:
        self.group = group
        self._shown = shown

    def textures(self) -> tuple[Texture, ...]:
        return self._shown
