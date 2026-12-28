"""The overlay UI on a render device: the HUD, the developer overlay and the screens drawn over a finished frame.

:class:`~OpenGLContext.ui.draw.OverlayRenderer` batches quads on the processor and flushes each batch with a GL draw.
:class:`DeviceOverlayRenderer` keeps that batching (every widget paints through the same calls) and records the batches
instead: the frame's vertices go to one buffer, and one render pass over the frame's colour target, with its colour
kept, draws each batch from its range with its texture, its blend (alpha, or additive for the focus glow) and its
scissor rectangle.  ``shaders/slang/overlay.slang`` is the GL program.  The font is the shader font's atlas
(``scenegraph/text/fonts``) read without a GL texture.

The pass hands the renderer the frame and the target before it asks the context to draw the overlay
(:meth:`DeviceOverlayRenderer.attach`).
"""
from __future__ import annotations

import io
import logging
import weakref
from typing import Any, Optional

import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.backends.common.renderpasses import begin_pass
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Pipeline, PrimitiveTopology,
    Sampler, SamplerBinding, ShaderStages, SourceProgram, Texture, TextureBinding, TextureFormat, TextureUsage,
    VertexAttribute,
    VertexFormat, VertexLayout,
)
from OpenGLContext.render import slang
from OpenGLContext.render.state import BLEND_ADDITIVE, BLEND_ALPHA, PipelineState
from OpenGLContext.scenegraph.text.shadertext import ShaderTextRenderer
from OpenGLContext.ui.draw import DISC_SIZE, STRIDE, OverlayRenderer, disc_coverage
from OpenGLContext.ui.geometry import Rect
from OpenGLContext.passes.layerguard import LayerGuard

log = logging.getLogger(__name__)

__all__ = ['VERTEX_LAYOUT', 'DeviceFont', 'DeviceOverlayRenderer', 'overlay_program']

_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.VERTEX),
    BindingLayout(1, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
)
#: A vertex: position, texture coordinate, colour and mask.
VERTEX_LAYOUT = VertexLayout(STRIDE * 4, (
    VertexAttribute(VertexFormat.FLOAT32X2, 0, 0), VertexAttribute(VertexFormat.FLOAT32X2, 8, 1),
    VertexAttribute(VertexFormat.FLOAT32X4, 16, 2), VertexAttribute(VertexFormat.FLOAT32, 32, 3)))


def overlay_program(device: Device) -> SourceProgram:
    """The program of ``shaders/slang/overlay.slang`` for ``device``: textured and coloured quads in pixels."""
    return slang.module_program(device, 'overlay', vertex='overlay_vertex', fragment='overlay_fragment')


class DeviceFont(ShaderTextRenderer):
    """The shader font's atlas as a device texture, with the measurements and glyph coordinates of
    :class:`ShaderTextRenderer`.
    """

    def __init__(self, device: Device, font_size: int = 16) -> None:
        super().__init__(font_size)
        self.device = device
        self.picture: Optional[Texture] = None

    def _create_font_texture(self) -> bool:
        assert self._atlas_module is not None
        from PIL import Image

        image = Image.open(io.BytesIO(self._atlas_module.get_png_data())).convert('RGBA')
        texels = np.ascontiguousarray(np.array(image, dtype=np.uint8))
        self.picture = self.device.create_texture(
            self._atlas_width, self._atlas_height, TextureFormat.RGBA8_UNORM,
            TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        self.picture.write(texels)
        return True

    def initialize(self) -> bool:
        if self._initialized:
            return True
        if not self._load_atlas_module() or not self._create_font_texture():
            return False
        self._initialized = True
        return True

    @property
    def texture(self) -> Any:
        """The atlas as the device texture the overlay's batches bind."""
        return self.picture


class DeviceOverlayRenderer(OverlayRenderer):
    """Draws an overlay stack into a device frame."""

    api = 'webgpu'

    def __init__(self, font_size: int, device: Device) -> None:
        super().__init__(font_size)
        self.device = device
        self._frame: Any = None
        self._target: Optional[Texture] = None
        self._batches: list[tuple[int, int, Any, str, Optional[Rect]]] = []
        self._chunks: list[np.ndarray] = []
        self._offset = 0
        self._buffer: Optional[Buffer] = None
        self._uniform: Optional[Buffer] = None
        self._sampler: Optional[Sampler] = None
        self._pipelines: dict[tuple, Pipeline] = {}
        self._groups: 'weakref.WeakKeyDictionary[Any, BindGroup]' = weakref.WeakKeyDictionary()
        #: Switch the overlay off where the device refuses its objects, or its font cannot be read.
        self._program_guard = LayerGuard('%s overlay renderer' % device.api, logger=log)
        self._font_guard = LayerGuard('%s overlay font' % device.api, logger=log)

    def outlived(self, context: Any) -> bool:
        """Whether the context's window system has replaced the device this renderer was made on."""
        return context.windowsystem.device is not self.device

    def attach(self, pass_: Any) -> None:
        """Take the frame and the colour target the pass is drawing into, which the overlay is drawn over."""
        self._frame = getattr(pass_, 'overlay_frame', None)
        self._target = getattr(pass_, 'overlay_target', None)

    # -- lifecycle ----------------------------------------------------------------------------
    def _buildProgram(self) -> bool:
        return self._program_guard.run(self._makeProgram) is True

    def _makeProgram(self) -> bool:
        self._sampler = self.device.create_sampler(filter='linear', wrap='clamp', mip_levels=1)
        self._uniform = self.device.create_buffer(BufferUsage.UNIFORM, size=16)
        self._white = self._uploadTexture(1, 1, b'\xff\xff\xff\xff')
        self._disc = self._uploadTexture(DISC_SIZE, DISC_SIZE, disc_coverage(DISC_SIZE))
        self._program = True
        return True

    def _buildFont(self) -> bool:
        return self._font_guard.run(self._makeFont) is True

    def _makeFont(self) -> bool:
        from OpenGLContext.ui.metrics import metrics_for

        text = DeviceFont(self.device, self.font_size)
        if not text.initialize() or not text.char_width:
            return False
        self._text = text
        self.metrics = metrics_for(text)
        return True

    def close(self) -> None:
        """Let go of the device objects."""
        self._pictures.close()
        self._white = self._disc = self._text = self._buffer = self._uniform = self._sampler = None
        self._program = None
        self._program_guard.reset()
        self._font_guard.reset()
        self._pipelines.clear()
        self._groups = weakref.WeakKeyDictionary()

    def _uploadTexture(self, width: int, height: int, data: bytes) -> Any:  # type: ignore[override]  # the GL renderer's is a static method answering a name
        texture = self.device.create_texture(width, height, TextureFormat.RGBA8_UNORM,
                                             TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        texture.write(np.frombuffer(data, dtype=np.uint8).reshape(height, width, 4))
        return texture

    def _deleteTexture(self, texture: Any) -> None:  # type: ignore[override]  # likewise
        self._groups.pop(texture, None)

    # -- the batches --------------------------------------------------------------------------
    def flush(self) -> None:
        """Keep the quads gathered so far as a batch in the state they were gathered in."""
        data = self.gathered()
        if data is None:
            return
        count = len(data) // STRIDE
        self._batches.append((self._offset, count, self._white if self._texture is None else self._texture, self._mode,
                              self._scissor))
        self._chunks.append(data)
        self._offset += count

    def pushScissor(self, rect: Rect) -> Optional[Rect]:
        self.flush()
        previous = self._scissor
        self._scissor = rect if previous is None else rect.clip(previous)
        return previous

    def popScissor(self, previous: Optional[Rect]) -> None:
        self.flush()
        self._scissor = previous

    def begin(self, viewport: tuple[int, int]) -> bool:
        width, height = int(viewport[0]), int(viewport[1])
        if not width or not height or self._target is None or not self.initialize():
            return False
        self._viewport = (width, height)
        assert self._uniform is not None
        self._uniform.write(np.array([width, height, 0, 0], np.float32))
        self._texture = None
        self._mode = self.BLEND
        self._scissor = None
        self._batches, self._chunks, self._offset = [], [], 0
        return True

    def end(self) -> None:
        """Draw the batches into the target, over what is there."""
        try:
            self.flush()
            if self._batches:
                self._record()
        finally:
            self._batches, self._chunks, self._offset = [], [], 0
            self._frame = self._target = None

    def pipeline(self, color_format: TextureFormat, additive: bool) -> Pipeline:
        key = (color_format, additive)
        found = self._pipelines.get(key)
        if found is None:
            state = PipelineState(topology=PrimitiveTopology.TRIANGLE_LIST,
                                  blend=BLEND_ADDITIVE if additive else BLEND_ALPHA)
            found = self._pipelines[key] = self.device.create_pipeline(pipelines.description(
                state, program=overlay_program(self.device),
                vertex_layouts=(VERTEX_LAYOUT,), bind_groups=(_GROUP,), color_format=color_format))
        return found

    def group(self, pipeline: Pipeline, texture: Texture) -> BindGroup:
        found = self._groups.get(texture)
        if found is None:
            assert self._uniform is not None and self._sampler is not None
            found = self._groups[texture] = self.device.create_bind_group(pipeline, 0, [
                BufferBinding(0, self._uniform), TextureBinding(1, texture), SamplerBinding(2, self._sampler)])
        return found

    def _record(self) -> None:
        target, frame = self._target, self._frame
        assert target is not None and frame is not None
        data = np.concatenate(self._chunks)
        if self._buffer is None or self._buffer.size < data.nbytes:
            self._buffer = self.device.create_buffer(BufferUsage.VERTEX, size=max(int(data.nbytes * 1.5), 4096))
            self._groups = weakref.WeakKeyDictionary()
        self._buffer.write(data)
        width, height = target.width, target.height
        with begin_pass(frame, target, None, clear=None) as encoder:
            encoder.set_vertex_buffer(0, self._buffer)
            current = None
            for first, count, texture, mode, scissor in self._batches:
                pipeline = self.pipeline(target.format, mode == self.ADD)
                if pipeline is not current:
                    encoder.set_pipeline(pipeline)
                    current = pipeline
                encoder.set_bind_group(0, self.group(pipeline, texture))
                x, y, w, h = (
                    (0, 0, width, height) if scissor is None else (scissor.x, scissor.y, scissor.width, scissor.height)
                )
                x0, x1 = max(x, 0), min(x + w, width)
                y0, y1 = max(y, 0), min(y + h, height)
                if x1 <= x0 or y1 <= y0:
                    continue
                encoder.set_scissor(x0, height - y1, x1 - x0, y1 - y0)
                encoder.draw(count, 1, 0, first_vertex=first)
