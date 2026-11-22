"""Render targets and passes on a WebGPU device; see :mod:`OpenGLContext.render.targets`.

WebGPU records a pass into a frame.  A :class:`WebGPUTarget` begins a pass in the frame it is given
(``begin(..., frame=frame)``), maps the ops to the frame's render pass and answers a
:class:`WebGPURenderPass` whose :attr:`~WebGPURenderPass.encoder` is the pass's command encoder, which draws
through the device's own calls.  The viewport and scissor rectangles of the interface count from the lower left,
as a GL pass's do, and the pass turns them over for WebGPU's top-left origin.

What WebGPU does not have is stated by the errors: a clear in the middle of a pass
(``DeviceUnavailable``, begin another pass with a ``CLEAR`` load), a read of a depth format with no defined
byte layout, a blit that scales or filters, and a store op of ``DISCARD``, which the device's pass does not
carry and which keeps the contents.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.render.device import (
    ColorOps, DepthOps, DeviceUnavailable, FilterMode, LoadOp, TargetIncomplete, TextureFormat, TextureTarget,
    TextureUsage,
)

__all__ = ['DeviceTexture', 'WebGPUReadback', 'WebGPURenderPass', 'WebGPUTarget', 'begin_pass', 'target_of']

Rect = tuple[int, int, int, int]


def _native(target: TextureTarget) -> Any:
    """The device's own texture of an attachment; a WebGPU target is made from WebGPU textures."""
    return cast(Any, target.texture).native


def _format(target: TextureTarget) -> TextureFormat:
    """The storage format of an attachment."""
    return cast(TextureFormat, cast(Any, target.texture).format)


def _rows(texels: np.ndarray, floats: bool) -> np.ndarray:
    """``texels`` as RGBA, bottom row first, as :meth:`~OpenGLContext.render.device.RenderTarget.read_color` answers."""
    channels = texels.shape[-1]
    if floats and texels.dtype == np.uint8:
        texels = texels.astype(np.float32) / 255.0
    full = np.zeros(texels.shape[:2] + (4,), dtype=texels.dtype)
    full[..., :channels] = texels
    if channels < 4:
        full[..., 3] = 1.0 if texels.dtype.kind == 'f' else 255
    return np.ascontiguousarray(full[::-1])


class WebGPURenderPass:
    """One render pass of a frame; its drawing calls are those of :attr:`encoder`."""

    def __init__(self, target: WebGPUTarget, manager: Any, encoder: Any, frame: Any = None) -> None:
        self.target = target
        self._frame = frame
        self._manager = manager
        #: The device's render pass encoder: ``set_pipeline``, ``set_bind_group``, ``draw`` and the rest.
        self.encoder = encoder
        self._live = True

    def __enter__(self) -> WebGPURenderPass:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.end()

    def _flip(self, x: int, y: int, width: int, height: int) -> Rect:
        return x, self.target.height - y - height, width, height

    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        """Map clip space to this rectangle of the target, in texels from the lower left."""
        self.encoder.set_viewport(*self._flip(x, y, width, height))

    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        """Discard fragments outside this rectangle, in texels from the lower left."""
        self.encoder.set_scissor(*self._flip(x, y, width, height))

    def clear_scissor(self) -> None:
        """Draw to the whole target again."""
        self.encoder.set_scissor(0, 0, self.target.width, self.target.height)

    def clear(self, color: Optional[Sequence[float]] = None, depth: Optional[float] = None,
              stencil: Optional[int] = None, attachment: Optional[int] = None) -> None:
        """Raises ``DeviceUnavailable``: a WebGPU pass clears with its load ops, so begin another pass with a ``CLEAR`` load."""
        raise DeviceUnavailable('a WebGPU pass clears at its start; begin another pass with a CLEAR load')

    def switch(self, target: WebGPUTarget, colors: Sequence[ColorOps] = (), depth: Optional[DepthOps] = None, *,
               viewport: Optional[Rect] = None) -> None:
        """End the render pass on this target and begin one on ``target`` in the same frame."""
        if not self._live:
            raise RuntimeError('the pass has ended')
        self._manager.__exit__(None, None, None)
        following = target.begin(colors, depth, viewport=viewport, frame=self._frame)
        self.target, self._manager, self.encoder = target, following._manager, following.encoder
        following._live = False

    def end(self) -> None:
        """Finish the pass in its frame."""
        if self._live:
            self._live = False
            self._manager.__exit__(None, None, None)


class WebGPUReadback:
    """Texels read from a target, held in arrays."""

    def __init__(self, arrays: list[np.ndarray], pending: Any = None) -> None:
        self._arrays: Optional[list[np.ndarray]] = arrays
        self._pending = pending

    def ready(self) -> bool:
        """Whether :meth:`result` returns without waiting."""
        return self._pending is None or bool(self._pending.ready())

    def result(self) -> list[np.ndarray]:
        """The reads in order; ``RuntimeError`` where they were taken or released."""
        if self._pending is not None:
            pending, self._pending = self._pending, None
            self._arrays = pending.result()
        arrays, self._arrays = self._arrays, None
        if arrays is None:
            raise RuntimeError('the readback was released or already read')
        return arrays

    def release(self) -> None:
        """Drop the texels."""
        if self._pending is not None:
            self._pending.release()
            self._pending = None
        self._arrays = None


class WebGPUTarget:
    """Colour and depth attachments of a WebGPU pass; see :mod:`OpenGLContext.render.targets`."""

    def __init__(self, resources: Any, colors: Sequence[TextureTarget], depth: Optional[TextureTarget],
                 label: str = '') -> None:
        self._resources = resources
        self.label = label
        self.colors: tuple[TextureTarget, ...] = tuple(colors)
        self.depth = depth
        self.width = self.height = 0
        self.samples = 1
        #: WebGPU names no framebuffer.
        self.framebuffer = 0
        self._measure()

    def __repr__(self) -> str:
        return '<WebGPUTarget %r %d colours %dx%d>' % (self.label, len(self.colors), self.width, self.height)

    def _measure(self) -> None:
        first = self.colors[0] if self.colors else self.depth
        if first is not None:
            self.width, self.height = first.size
            self.samples = max(1, int(getattr(first.texture, 'samples', 1)))

    def set_color(self, index: int, target: TextureTarget) -> None:
        """Make ``target`` colour attachment ``index``."""
        if not 0 <= index <= len(self.colors):
            raise IndexError('colour attachment %d: the target has %d' % (index, len(self.colors)))
        found = list(self.colors)
        found[index:index + 1] = [target]
        self.colors = tuple(found)
        self._measure()

    def set_depth(self, target: Optional[TextureTarget]) -> None:
        """Make ``target`` the depth attachment, or give the target none."""
        self.depth = target
        self._measure()

    def check(self) -> None:
        """``TargetIncomplete`` where the attachments are not a set a pass draws into."""
        if not self.colors and self.depth is None:
            raise TargetIncomplete('the target %r has no attachment' % (self.label,), 'MISSING_ATTACHMENT')
        for target in self.colors:
            if _format(target).is_depth:
                raise TargetIncomplete(
                    'the target %r has a depth texture as a colour attachment' % (self.label,), 'INCOMPLETE_ATTACHMENT')
        if self.depth is not None and not _format(self.depth).is_depth:
            raise TargetIncomplete(
                'the target %r has a colour texture as its depth attachment' % (self.label,), 'INCOMPLETE_ATTACHMENT')
        for target in (*self.colors, *((self.depth,) if self.depth else ())):
            usage = getattr(getattr(target.texture, 'description', None), 'usage', None)
            if usage is not None and TextureUsage.RENDER not in usage:
                raise TargetIncomplete(
                    'the target %r has an attachment made without the RENDER usage' % (self.label,), 'INCOMPLETE_ATTACHMENT')
        if len({target.size for target in (*self.colors, *((self.depth,) if self.depth else ()))}) > 1:
            raise TargetIncomplete('the target %r has attachments of different sizes' % (self.label,), 'INCOMPLETE_DIMENSIONS')

    def begin(self, colors: Sequence[ColorOps] = (), depth: Optional[DepthOps] = None, *,
              viewport: Optional[Rect] = None, frame: Any = None) -> WebGPURenderPass:
        """Begin a pass in ``frame``, which WebGPU needs; ``ValueError`` where there is none."""
        if frame is None:
            raise ValueError('a WebGPU pass is recorded into a frame: begin(..., frame=device.begin_frame())')
        self.check()
        count = len(self.colors)
        if colors and len(colors) not in (1, count):
            raise ValueError('a pass on %d colour attachments has %d colour ops: give one for each, or one for all'
                             % (count, len(colors)))
        ops = (tuple(colors) * count if len(colors) == 1 else tuple(colors)) if count else ()
        clears: list[Optional[tuple[float, ...]]] = [
            op.clear if op.load is LoadOp.CLEAR else None for op in ops] if ops else [None] * count
        first = self.colors[0] if self.colors else None
        manager = frame.render_pass(
            None if first is None else _native(first),
            None if self.depth is None else _native(self.depth),
            clear=clears[0] if clears else None,
            depth_layer=0 if self.depth is None else self.depth.layer,
            color_layer=0 if first is None else first.layer,
            color_level=0 if first is None else first.level,
            keep_depth=depth is None or depth.load is not LoadOp.CLEAR,
            extra_colors=[_native(target) for target in self.colors[1:]],
            extra_clears=clears[1:],
            depth_clear=1.0 if depth is None else depth.clear,
            depth_read_only=depth is not None and depth.read_only)
        encoder = manager.__enter__()
        rendering = WebGPURenderPass(self, manager, encoder, frame)
        if viewport is not None:
            rendering.set_viewport(*viewport)
            rendering.set_scissor(*viewport)
        return rendering

    def read_color(self, x: int, y: int, width: int, height: int, attachment: int = 0,
                   floats: bool = False) -> np.ndarray:
        """RGBA of a rectangle, bottom row first, waiting for the GPU."""
        target = self.colors[attachment]
        level_width, level_height = target.size
        device = self._resources.device
        top = level_height - y - height
        texels = device.read_texture(_native(target), target.layer, target.level, (x, top, width, height))
        return _rows(texels, floats)

    def read_depth(self, x: int, y: int, width: int = 1, height: int = 1) -> np.ndarray:
        """Depth of a rectangle, bottom row first; ``DeviceUnavailable`` for a format with no defined byte layout."""
        if self.depth is None:
            return np.ones((height, width), dtype=np.float32)
        target = self.depth
        if not _format(target).value.endswith('32float'):
            raise DeviceUnavailable('%s has no byte layout WebGPU can read back' % (_format(target).value,))
        top = target.size[1] - y - height
        texels = self._resources.device.read_texture(_native(target), target.layer, target.level, (x, top, width, height))
        return np.ascontiguousarray(texels[::-1, :, 0].astype(np.float32))

    def read_stencil(self, x: int, y: int, width: int = 1, height: int = 1) -> np.ndarray:
        """Raises ``DeviceUnavailable``: the device reads no stencil."""
        raise DeviceUnavailable('the WebGPU device reads no stencil texture')

    def read_points(self, points: Sequence[tuple[int, int]], *, color: Optional[int] = 0,
                    depth: bool = False, frame: Any = None) -> WebGPUReadback:
        """Single texels; asynchronous where ``frame`` is given, and read at once where it is not.

        With a frame the copies are recorded in it and the readback is ready after the frame is submitted.
        """
        spots = [(int(x), int(y)) for x, y in points]
        if self.width and any(not (0 <= x < self.width and 0 <= y < self.height) for x, y in spots):
            raise ValueError('a point is outside the %dx%d target: %s' % (self.width, self.height, spots))
        if depth and not (self.depth is not None and _format(self.depth).value.endswith('32float')):
            raise DeviceUnavailable('this target has no depth WebGPU can read back')
        reads: list[tuple[Any, list[tuple[int, int]]]] = []
        if color is not None:
            reads.append((_native(self.colors[color]), [(x, self.height - 1 - y) for x, y in spots]))
        if depth and self.depth is not None:
            reads.append((_native(self.depth), [(x, self.height - 1 - y) for x, y in spots]))
        if frame is not None:
            return WebGPUReadback([], frame.read_texels(reads))
        device = self._resources.device
        arrays = []
        for texture, texels in reads:
            arrays.append(np.stack([device.read_texture(texture, 0, 0, (x, y, 1, 1))[0, 0] for x, y in texels]).reshape(len(texels), -1))
        return WebGPUReadback(arrays)

    def blit(self, destination: WebGPUTarget, source: Optional[Rect] = None, target: Optional[Rect] = None, *,
             color: bool = True, depth: bool = False, filter: FilterMode = FilterMode.NEAREST,
             attachment: int = 0, frame: Any = None) -> None:
        """Copy a rectangle to ``destination`` in ``frame``; the rectangles are the same size, as a texture copy has no scaling."""
        if frame is None:
            raise ValueError('a WebGPU copy is recorded into a frame: blit(..., frame=device.begin_frame())')
        if depth:
            raise DeviceUnavailable('WebGPU copies depth only between textures of the same depth format')
        sx, sy, width, height = source if source is not None else (0, 0, self.width, self.height)
        dx, dy, dw, dh = target if target is not None else (0, 0, width, height)
        if (dw, dh) != (width, height):
            raise ValueError('a WebGPU copy does not scale: %dx%d to %dx%d' % (width, height, dw, dh))
        if color:
            one, two = self.colors[attachment], destination.colors[0]
            frame.copy_texture(
                _native(one), _native(two), width, height,
                (sx, one.size[1] - sy - height), (dx, two.size[1] - dy - height), one.level, two.level)

    def delete(self) -> None:
        """Nothing is made for a target until a pass begins, and the attachments are the caller's."""


class DeviceTexture:
    """A texture of the device's own interface (:class:`~OpenGLContext.renderapi.rhi.Texture`) as the texture of a :class:`~OpenGLContext.render.device.TextureTarget`."""

    samples = 1

    def __init__(self, native: Any) -> None:
        self.native = native
        self.width: int = native.width
        self.height: int = native.height
        self.format = TextureFormat(native.format)


def target_of(color: Optional[Any], depth: Optional[Any] = None, *, extra_colors: Sequence[Any] = (),
              color_layer: int = 0, color_level: int = 0, depth_layer: int = 0) -> WebGPUTarget:
    """A target of device textures: ``color`` (its layer and level) and ``extra_colors``, and ``depth`` (its layer)."""
    colors = [] if color is None else [TextureTarget(DeviceTexture(color), color_level, color_layer)]
    colors.extend(TextureTarget(DeviceTexture(texture)) for texture in extra_colors)
    return WebGPUTarget(None, colors, None if depth is None else TextureTarget(DeviceTexture(depth), 0, depth_layer))


def begin_pass(frame: Any, color: Optional[Any], depth: Optional[Any] = None, *,
               clear: Optional[Sequence[float]] = (0.0, 0.0, 0.0, 1.0), keep_depth: bool = False,
               extra_colors: Sequence[Any] = (), color_layer: int = 0, color_level: int = 0, depth_layer: int = 0,
               rect: Optional[Rect] = None, depth_read_only: bool = False) -> WebGPURenderPass:
    """Begin a pass in ``frame`` on device textures; the pass is :class:`WebGPURenderPass`.

    ``clear`` None keeps the colour (every colour attachment starts as ``clear`` says), ``keep_depth`` keeps the depth, and
    ``rect`` is the viewport and scissor in texels from the lower left.  With ``depth_read_only`` the depth is kept, tested
    against and not written, and the draws of the pass may sample it.
    """
    target = target_of(color, depth, extra_colors=extra_colors, color_layer=color_layer, color_level=color_level,
                       depth_layer=depth_layer)
    ops = ColorOps(LoadOp.LOAD) if clear is None else ColorOps(LoadOp.CLEAR, clear=cast(Any, tuple(float(v) for v in clear)))
    return target.begin(
        (ops,) if target.colors else (),
        None if depth is None else DepthOps(LoadOp.LOAD if keep_depth or depth_read_only else LoadOp.CLEAR, read_only=depth_read_only),
        viewport=rect, frame=frame)
