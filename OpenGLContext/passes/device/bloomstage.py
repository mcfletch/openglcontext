"""The bloom of a device pass: the scene's HDR target, the blur of its glow and the composite that tone maps the frame.

:class:`DeviceBloom` keeps the targets and the block of the post-process draws from frame to frame.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import Optional

import numpy as np

from OpenGLContext.passes.device import temporalresolve
from OpenGLContext.passes.device.framedraws import (Planned)
from OpenGLContext.passes.device.drawpipelines import (
    HDR_FORMAT, DevicePipelines)
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.passes.device.texturestage import DeviceTextures
from OpenGLContext.passes import bloomkernel
from OpenGLContext.backends.common import pipelines
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, Pipeline, SamplerBinding,
        ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage,
)
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState

log = logging.getLogger(__name__)


POST_UNIFORM_GROUP = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT, dynamic=True),)


POST_IMAGE_GROUP = (
    BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
)


#: Bytes of one post-process block: settings, direction and bounds, four floats each, and the blur's rows of taps.
POST_BYTES = 48 + 16 * bloomkernel.MAX_ROWS


def post_block(settings: Sequence[float], direction: Sequence[float], bounds: Sequence[float],
               taps: Optional[np.ndarray] = None) -> np.ndarray:
    """The floats of one post-process block (``Post`` of ``bloom.slang``): its settings, direction and bounds, and the
    blur's rows of taps."""
    reads = np.zeros((bloomkernel.MAX_ROWS, 4), dtype=np.float32) if taps is None else taps
    return np.concatenate([np.array([settings, direction, bounds], dtype=np.float32), reads])


class _Bloom:
    """The scene's HDR target and the two half-size targets the glow is blurred between.

    The scene target is made where the frame is drawn into it; a frame drawn into the temporal resolve's target has
    none.
    """

    def __init__(self, device: Device, width: int, height: int, with_scene: bool = True) -> None:
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
        self.size = (width, height)
        self.half = (max(1, width // 2), max(1, height // 2))
        self.scene = device.create_texture(width, height, HDR_FORMAT, usage) if with_scene else None
        self.ping = (device.create_texture(*self.half, HDR_FORMAT, usage),
            device.create_texture(*self.half, HDR_FORMAT, usage))
        #: Whether a compute shader writes the bright pass, as the temporal resolve does on a SPIR-V device.
        self.storage = temporalresolve.computes(device)
        #: The target of the bright pass, which the blur reads first: a texture with storage usage where the resolve
        #: writes it, ``ping[0]`` where a draw does.
        self.bright = device.create_texture(*self.half, HDR_FORMAT, usage
            | TextureUsage.STORAGE) if self.storage else self.ping[0]
        #: The half-size target the last composite read the glow from, None before one has.
        self.glow: Optional[Texture] = None


def color_format_of(texture: Texture) -> TextureFormat:
    """The format of a colour target."""
    return texture.format


def texel_bounds(size: tuple[int, int]) -> tuple[float, float, float, float]:
    """The texture coordinates of the first and last texel centres of a texture ``size`` pixels square-on."""
    return (0.5 / size[0], 0.5 / size[1], 1.0 - 0.5 / size[0], 1.0 - 0.5 / size[1])


class DeviceBloom:
    """The bloom of a pass's frames, with its targets on one device."""

    def __init__(self, state: FrameState, textures: DeviceTextures, drawing: DevicePipelines,
                 forget_bindings: Callable[[], None]) -> None:
        self.state = state
        self._textures = textures
        self._pipelines = drawing
        #: Lets go the bind groups made with a texture that is made again.
        self._forget_bindings = forget_bindings
        self.chain: Optional[_Bloom] = None
        self._post_buffer: Optional[Buffer] = None

    def bloom_chain(self, device: Device, width: int, height: int, with_scene: bool = True) -> _Bloom:
        """The bloom targets for a frame of this size, made again when it changes or when a scene target is wanted that
        it has none of."""
        held = self.chain
        if held is None or held.size != (width, height) or (with_scene and held.scene is None):
            self.chain = _Bloom(device, width, height, with_scene)
            self._forget_bindings()
        assert self.chain is not None
        return self.chain

    def post_pipeline(self, device: Device, name: str, entry: str, target: TextureFormat) -> Pipeline:
        key = ('post', name)
        if key not in self._pipelines.made:
            self._pipelines.made[key] = device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(device, 'bloom', vertex='screen_vertex', fragment=entry),
                bind_groups=(POST_UNIFORM_GROUP, POST_IMAGE_GROUP), color_format=target))
        return self._pipelines.made[key]

    def encode_bloom(self, device: Device, frame: Frame, chain: _Bloom, color: Texture,
                     planned: Planned, source: Optional[Texture] = None, bright: Optional[Texture] = None) -> None:
        """The bright pass, the blur and the composite of the HDR scene into ``color``, as bloom.py does them.

        The scene's pixels above the threshold are blurred at half size and added back,
        scaled, before the frame's tone curve and encoding.  ``source`` is the HDR image, the chain's own scene
        target where it is None.  A frame with no glow (``planned.glow`` False) is composited alone, which tone-maps it.
        ``bright`` is the target of the bright pass where the temporal resolve has written it, which is then not drawn.
        """
        from OpenGLContext.passes.bloom import BloomPass

        image = source if source is not None else chain.scene
        assert image is not None, 'the composite reads an HDR image'
        iterations, passes = bloomkernel.blur_plan(chain.half, BloomPass.BLUR_ITERATIONS)
        steps = passes if planned.glow else 0
        align = device.uniform_alignment
        stride = -(-POST_BYTES // align) * align
        full, half = texel_bounds((image.width, image.height)), texel_bounds(chain.half)
        settings = (BloomPass.THRESHOLD, BloomPass.STRENGTH if planned.glow else 0.0, float(planned.tone), 1.0
            if planned.linear else 0.0)
        blur_rows = bloomkernel.taps(iterations)
        taps = np.zeros((bloomkernel.MAX_ROWS, 4), dtype=np.float32)
        taps[:len(blur_rows), :2] = blur_rows
        blocks = []
        if planned.glow:
            blocks.append(post_block((settings[0], 0, 0, 0), (0, 0, 0, 0), full))
            for index in range(steps):
                direction = (1.0 / chain.half[0], 0.0) if index % 2 == 0 else (0.0, 1.0 / chain.half[1])
                blocks.append(post_block(settings, (*direction, len(blur_rows), 0), half, taps))
        blocks.append(post_block(settings, (0, 0, 0, 0), half))
        composite_block = len(blocks) - 1
        packed = bytearray(stride * len(blocks))
        for index, block in enumerate(blocks):
            packed[index * stride:index * stride + POST_BYTES] = block.tobytes()
        post = self._post_buffer
        if post is None or post.size < len(packed):
            post = self._post_buffer = device.create_buffer(BufferUsage.UNIFORM, size=len(packed))
            self._forget_bindings()
        post.write(bytes(packed))
        if 'post' not in self._textures.samplers:
            self._textures.samplers['post'] = device.create_sampler(filter='linear', wrap='clamp')
        sampler = self._textures.samplers['post']

        def draw(pipeline: Pipeline, target: Texture, image: Texture, glow: Texture,
                 block: int) -> None:
            with frame.render_pass(target, None, clear=(0.0, 0.0, 0.0, 1.0)) as encoder:
                encoder.set_pipeline(pipeline)
                encoder.set_bind_group(0, self._pipelines.group_for(
                    device, pipeline, 0, ('post-settings', pipeline),
                    lambda: [BufferBinding(0, post, size=POST_BYTES)]),
                    offsets=(block * stride,))
                encoder.set_bind_group(1, self._pipelines.group_for(
                    device, pipeline, 1, ('post-images', pipeline, image, glow),
                    lambda: [TextureBinding(0, image), SamplerBinding(1, sampler),
                             TextureBinding(2, glow)]))
                encoder.draw(3)

        composite = self.post_pipeline(device, 'composite', 'composite_fragment', color_format_of(color))
        glow = chain.bright
        if planned.glow:
            if bright is not chain.bright:
                draw(self.post_pipeline(device, 'bright', 'bright_fragment', HDR_FORMAT), chain.bright, image, image, 0)
            blur = self.post_pipeline(device, 'blur', 'blur_fragment', HDR_FORMAT)
            first = 1 if chain.bright is chain.ping[0] else 0
            for index in range(steps):
                written = chain.ping[(first + index) % 2]
                draw(blur, written, glow, glow, 1 + index)
                glow = written
        draw(composite, color, image, glow, composite_block)
        chain.glow = glow if planned.glow else None
