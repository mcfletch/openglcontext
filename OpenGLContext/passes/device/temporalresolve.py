"""Temporal anti-aliasing and upscaling on a render device: the scene target, the history and the resolve.

``quality.temporalAA`` of ``taa`` or ``taau`` draws the frame of a one-part window through a projection moved by the
sub-pixel offset of :class:`~OpenGLContext.passes.temporalaa.ProjectionJitter`, into a linear HDR colour target and a
depth target of ``quality.renderScale`` times the window's size, and :class:`HistoryResolve` blends that frame into the
history of the frames before it: a compute shader on a Vulkan device (``shaders/slang/taa_compute.slang``), a draw
elsewhere (``taa_resolve.slang``), with the same arithmetic (``_taa.slang``). The bloom composite then reads the
resolved image, tone-maps it and writes the window's colour target.

The frame plan, the jitter and the arithmetic of the resolve's settings are those of the GL resolve
(:mod:`~OpenGLContext.passes.temporaldriver`, :mod:`~OpenGLContext.passes.taapass`). A frame is resolved only where
the window is one view and no pointer event is waiting for a pick; any other frame is drawn as it would be with
the option off, and the history is carried over it.
"""
from __future__ import annotations

import dataclasses
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.passes import temporalaa
from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.taapass import camera_motion_pixels, colour_box_sigmas, kernel_sigma
from OpenGLContext.passes.temporaldriver import TemporalDriver
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, BufferBinding, BufferUsage, ComputePipelineDescription, Device, Frame,
    GpuTimer, Pipeline,
    Sampler, SamplerBinding, ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage,
)
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState

log = logging.getLogger(__name__)

__all__ = ['HDR_FORMAT', 'RESOLVE_BYTES', 'ResolveSettings', 'resolve_settings', 'SceneTarget', 'HistoryResolve',
           'DeviceTemporal', 'computes', 'unsupported_reason']

#: The linear colour format the scene is drawn in and the history is held in.
HDR_FORMAT = TextureFormat.RGBA16_FLOAT

#: Bytes of the resolve's uniform block: the reprojection matrix and five vectors.
RESOLVE_BYTES = 64 + 4 * 16

_SETTINGS_GROUP = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT),)
_IMAGE_GROUP = (
    BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.DEPTH_TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(3, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
    BindingLayout(4, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
)


#: The same for the compute shader, which writes the history and the bloom's bright pass as the second and third
#: bindings of the settings' group.
_GROUPED_SETTINGS_GROUP = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.COMPUTE),
                           BindingLayout(1, BindingKind.STORAGE_TEXTURE, ShaderStages.COMPUTE),
                           BindingLayout(2, BindingKind.STORAGE_TEXTURE, ShaderStages.COMPUTE))
_GROUPED_IMAGE_GROUP = tuple(dataclasses.replace(slot, visibility=ShaderStages.COMPUTE) for slot in _IMAGE_GROUP)
#: The output pixels across and down a thread group of the compute shader.
_GROUP_PIXELS = 8


def computes(device: Device) -> bool:
    """Whether the resolve of ``device`` is a compute shader, which can write the bloom's bright pass as well."""
    return device.shader_language == 'spirv'


def unsupported_reason(device: Device) -> Optional[str]:
    """Why ``device`` cannot resolve a frame, or None where it can."""
    if not getattr(device, 'depth_texel_reads', True):
        return 'the device cannot read a depth texture texel by texel'
    return None


@dataclass(frozen=True)
class ResolveSettings:
    """The values of the resolve's uniform block, which the GL resolve's block holds too."""

    #: The unjittered current NDC to the previous frame's NDC, for this camera, in the row-vector convention.
    reproject: np.ndarray
    #: This frame's jitter in NDC, 1 where the history is usable, and this frame's weight.
    jitter: tuple[float, float, float, float]
    #: One output texel and one scene texel, in texture coordinates.
    texel: tuple[float, float, float, float]
    #: The colour box's half-width in standard deviations, the kernel's 1 / (2 sigma^2), the cap on the weight a history
    #: keeps, and 1 where the motion texture is read.
    clip: tuple[float, float, float, float]
    #: The bloom's bright-pass threshold, and 1 where the compute shader writes the bright pass.
    glow: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    def pack(self) -> bytes:
        """The block's bytes, matrix first."""
        return framescene.matrix_bytes(self.reproject) + np.array(
            [self.jitter, self.texel, self.clip, self.glow], dtype=np.float32).tobytes()


def resolve_settings(frame: temporalaa.FramePlan, current: np.ndarray, previous: Optional[np.ndarray],
                     history_length: int, fresh: bool = False, own_motion: bool = False) -> ResolveSettings:
    """The resolve's block for ``frame``, whose camera's world-to-clip matrix is ``current`` and the frame before's
    ``previous``.

    ``fresh`` is True where the history textures were made for this frame, so that there is nothing in them to read;
    ``own_motion`` where the frame has a motion texture (:mod:`~OpenGLContext.passes.device.motionbuffers`).
    """
    width, height = frame.output_size
    inside_width, inside_height = frame.internal_size
    usable = frame.history_valid and not fresh and previous is not None
    reproject = np.identity(4)
    if usable:
        assert previous is not None
        reproject = framescene.inverse_of(current) @ previous
    speed = camera_motion_pixels(reproject, (width, height)) if usable else 0.0
    weight = 1.0 / min(max(frame.accumulated, 0) + 1, max(1, history_length))
    sigma = kernel_sigma(inside_width / width)
    return ResolveSettings(
        reproject=reproject,
        jitter=(2.0 * frame.jitter[0] / inside_width, 2.0 * frame.jitter[1] / inside_height, 1.0 if usable else 0.0,
                weight),
        texel=(1.0 / width, 1.0 / height, 1.0 / inside_width, 1.0 / inside_height),
        clip=(colour_box_sigmas(speed), 1.0 / (2.0 * sigma * sigma),
              max(1, history_length) * 2.0 * math.pi * sigma * sigma, 1.0 if own_motion else 0.0))


class SceneTarget:
    """The colour and depth targets a resolved frame is drawn into, ``size`` pixels across and high."""

    def __init__(self, device: Device, size: tuple[int, int], depth_format: TextureFormat,
                 readable: bool = False) -> None:
        width, height = size
        self.size = size
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | (TextureUsage.COPY_SRC if readable else TextureUsage(0))
        self.color = device.create_texture(width, height, HDR_FORMAT, usage)
        self.depth = device.create_texture(width, height, depth_format, usage)


class HistoryResolve:
    """The history of one view and the pass that blends a frame into it, recorded into the frame being encoded.

    :meth:`begin` names the :class:`~OpenGLContext.render.device.Frame` that :meth:`resolve` records into.
    The history is two textures of the window's size, written in turn; the one the last resolve wrote is read.

    ``compute`` says whether a compute shader writes it, which needs a device that binds storage textures; None asks the
    device. A frame whose scene is larger than its history is drawn either way, since a group of the compute shader
    holds no more scene pixels than one for each of its own.

    :attr:`glow` is a target for the bloom's bright pass, which the compute shader writes while it holds the pixels it
    resolves.
    """

    def __init__(self, device: Device, compute: Optional[bool] = None) -> None:
        self._device = device
        self._compute = computes(device) if compute is None else compute
        #: Whether the last resolve was the compute shader's.
        self.computed = False
        self._grouped: Optional[Pipeline] = None
        #: The compute shader's bind group of the settings and the textures it writes, by those textures.
        self._grouped_targets: dict[tuple[Texture, Texture], BindGroup] = {}
        #: The target of the bloom's bright pass and its threshold, which the next :meth:`resolve` writes where it can
        #: and then forgets; what the last resolve wrote it into, None where it did not.
        self.glow: Optional[tuple[Texture, float]] = None
        self.glowed: Optional[Texture] = None
        #: What the compute shader writes where there is no bright pass to write.
        self._no_glow: Optional[Texture] = None
        self._pipeline: Optional[Pipeline] = None
        self._sampler: Optional[Sampler] = None
        self._buffer = device.create_buffer(BufferUsage.UNIFORM, size=RESOLVE_BYTES)
        self._history: list[Texture] = []
        #: What the resolve binds where the frame has no motion texture.
        self._no_motion = device.create_texture(1, 1, HDR_FORMAT, TextureUsage.SAMPLED)
        self._size: Optional[tuple[int, int]] = None
        self._write = 0
        self._previous: Optional[np.ndarray] = None
        self._groups: dict[tuple[Any, ...], BindGroup] = {}
        self._settings_group: Optional[BindGroup] = None
        self._commands: Optional[Frame] = None

    def begin(self, commands: Frame) -> None:
        """The frame the next :meth:`resolve` records into."""
        self._commands = commands

    @property
    def size(self) -> Optional[tuple[int, int]]:
        """What the history is sized for, or None while there is none."""
        return self._size

    def _fit(self, size: tuple[int, int]) -> bool:
        """The history for ``size``; True where it was made new and so holds nothing."""
        if self._size == size:
            return False
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
        if self._compute:
            usage |= TextureUsage.STORAGE
        self._history = [self._device.create_texture(*size, HDR_FORMAT, usage) for _ in range(2)]
        self._groups.clear()
        self._grouped_targets.clear()
        self._size = size
        self._write = 0
        self._previous = None
        return True

    def _pipeline_for(self, compute: bool) -> Pipeline:
        if self._sampler is None:
            self._sampler = self._device.create_sampler(filter='linear', wrap='clamp')
        if compute:
            if self._grouped is None:
                self._grouped = self._device.create_compute_pipeline(ComputePipelineDescription(
                    slang.module_program(self._device, 'taa_compute', compute='resolve_compute'),
                    (_GROUPED_SETTINGS_GROUP, _GROUPED_IMAGE_GROUP)))
            return self._grouped
        if self._pipeline is None:
            self._pipeline = self._device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(self._device, 'taa_resolve', vertex='screen_vertex',
                                                              fragment='resolve_fragment'),
                bind_groups=(_SETTINGS_GROUP, _IMAGE_GROUP), color_format=HDR_FORMAT))
        return self._pipeline

    def resolve(self, scene: Texture, depth: Texture, frame: temporalaa.FramePlan, view_projection: np.ndarray,
                history_length: int = temporalaa.HISTORY_LENGTH, motion: Any = None, surface: Any = None) -> Texture:
        """Record the blend of the frame into the history; answers the texture that will hold the result.

        ``scene`` and ``depth`` are the frame as drawn with ``frame.jitter``, ``frame.internal_size`` pixels across and
        high, and the texture answered is ``frame.output_size``. ``view_projection`` is the camera's world-to-clip
        matrix without the jitter, in the row-vector convention and the depth range of OpenGL's -1 to 1. ``motion`` is
        the texture the motion pass drew (:mod:`~OpenGLContext.passes.device.motionbuffers`) or None: where its alpha is
        1 the history is found by the motion it holds in place of the camera's. ``surface`` is accepted for the GL
        resolve's signature and unused. The texture answered is valid until the next call.
        """
        commands = self._commands
        if commands is None:
            raise RuntimeError('begin() names the frame a resolve is recorded into')
        fresh = self._fit(frame.output_size)
        current = np.asarray(view_projection, dtype=np.float64)
        settings = resolve_settings(frame, current, self._previous, history_length, fresh, motion is not None)
        (inside_width, inside_height), (width, height) = frame.internal_size, frame.output_size
        compute = self._compute and inside_width <= width and inside_height <= height
        glow, self.glow = self.glow, None
        bright = glow[0] if compute and glow is not None and self._takes_glow(glow[0], (width, height)) else None
        if bright is not None:
            assert glow is not None
            settings = dataclasses.replace(settings, glow=(glow[1], 1.0, 0.0, 0.0))
        self._buffer.write(settings.pack())
        pipeline = self._pipeline_for(compute)
        assert self._sampler is not None
        read, write = self._history[1 - self._write], self._history[self._write]
        own = motion if motion is not None else self._no_motion
        key = (compute, scene, depth, read, own)
        images = self._groups.get(key)
        if images is None:
            if len(self._groups) > 8:
                self._groups.clear()
            images = self._groups[key] = self._device.create_bind_group(pipeline, 1, [
                TextureBinding(0, scene), TextureBinding(1, depth), TextureBinding(2, read),
                SamplerBinding(3, self._sampler), TextureBinding(4, own)])
        if compute:
            beside = bright if bright is not None else self._nothing_to_glow()
            targets = self._grouped_targets.get((write, beside))
            if targets is None:
                if len(self._grouped_targets) > 8:
                    self._grouped_targets.clear()
                targets = self._grouped_targets[write, beside] = self._device.create_bind_group(pipeline, 0, [
                    BufferBinding(0, self._buffer, size=RESOLVE_BYTES), TextureBinding(1, write),
                    TextureBinding(2, beside)])
            with commands.compute_pass(writes=(write,) if bright is None else (write, bright)) as grouped:
                grouped.set_pipeline(pipeline)
                grouped.set_bind_group(0, targets)
                grouped.set_bind_group(1, images)
                grouped.dispatch((width + _GROUP_PIXELS - 1) // _GROUP_PIXELS,
                                 (height + _GROUP_PIXELS - 1) // _GROUP_PIXELS, 1)
        else:
            if self._settings_group is None:
                self._settings_group = self._device.create_bind_group(
                    pipeline, 0, [BufferBinding(0, self._buffer, size=RESOLVE_BYTES)]
                )
            with commands.render_pass(write, None, clear=(0.0, 0.0, 0.0, 1.0)) as encoder:
                encoder.set_pipeline(pipeline)
                encoder.set_bind_group(0, self._settings_group)
                encoder.set_bind_group(1, images)
                encoder.draw(3)
        self.computed = compute
        self.glowed = bright
        self._previous = current
        self._write = 1 - self._write
        return write

    @staticmethod
    def _takes_glow(target: Texture, size: tuple[int, int]) -> bool:
        """Whether a shader writes ``target`` as the bright pass of a picture of ``size``: it is half the size, whole
        pixels of it a 2 by 2 of the picture's.
        """
        return (
            bool(target.usage & TextureUsage.STORAGE) and size[0] == 2 * target.width and size[1] == 2 * target.height
        )

    def _nothing_to_glow(self) -> Texture:
        if self._no_glow is None:
            self._no_glow = self._device.create_texture(1, 1, HDR_FORMAT, TextureUsage.STORAGE)
        return self._no_glow

    def debug_textures(self) -> dict[str, Texture]:
        """The history the last resolve wrote, as ``history``, for :mod:`~OpenGLContext.passes.device.debugtargets`."""
        if not self._history or self._previous is None:
            return {}
        return {'history': self._history[1 - self._write]}

    def release(self) -> None:
        """Give back the history; the next :meth:`resolve` makes it again."""
        self._history = []
        self._groups.clear()
        self._grouped_targets.clear()
        self._settings_group = None
        self._size = None
        self._previous = None
        self._commands = None


class DeviceTemporal:
    """The temporal anti-aliasing of one WebGPU pass: the driver that plans frames, the targets and the resolve."""

    def __init__(self, device: Device, note: Callable[[str, str], None]) -> None:
        self._device = device
        #: Says once, for a key, that the option is not applied to a frame.
        self._note = note
        self._resolve = HistoryResolve(device)
        self.driver = TemporalDriver(make_resolve=lambda: self._resolve)
        self._scene: Optional[SceneTarget] = None
        #: Whether the scene target's textures are copy sources, which the debug targets of the frame read them through.
        self.readable = False
        self._reason = unsupported_reason(device)
        #: Whether the frame being drawn was planned to be resolved.
        self._planned = False
        #: The GPU timer ``quality.adapt`` is driven by, made when the option is first on; whether the device has none;
        #: the readings taken from it; and the scale of the frame whose passes are being timed, None while none is.
        self._timer: Optional[GpuTimer] = None
        self._no_timer = False
        self._readings = 0
        self._timing: Optional[float] = None

    def restart(self, keep_history: bool) -> None:
        """Begin the jitter cycle again at the next frame, and the history too unless ``keep_history``
        (:meth:`~OpenGLContext.passes.temporalaa.TemporalPlan.restart`)."""
        self.driver.plan.restart(keep_history)

    def next_frame(self) -> None:
        """Start a frame: until :meth:`begin` plans it, it is one that is not resolved."""
        self._planned = False

    def begin(self, context: Any, scene: Any, platform: Any, projection: np.ndarray, model_view: np.ndarray,
              window: tuple[int, int]) -> Optional[tuple[int, int]]:
        """Plan the frame about to be drawn with ``projection``; the size it is drawn at, or None where it is drawn as
        it would be with the option off.

        ``projection`` and ``model_view`` are the camera's, row-vector, without a jitter. A frame the option cannot
        resolve says why once.
        """
        driver = self.driver
        driver.configure(context)
        if not driver.wanted:
            self.release()
            return None
        if self._reason is not None:
            self._note('temporal-device', 'quality.temporalAA is off: %s' % (self._reason,))
            return None
        view = _View(platform, np.asarray(model_view, dtype=np.float64) @ np.asarray(projection, dtype=np.float64))
        if not driver.begin_draw([view], window, scene):
            return None
        self._planned = True
        return driver.scene_size([view], window)

    def jitter(self, projection: np.ndarray) -> np.ndarray:
        """``projection`` moved by the offset of the frame begun."""
        return np.asarray(self.driver.jitter(projection))

    def end(self) -> None:
        """Stop jittering: what is built from here on is built with the camera's own projection."""
        self.driver.end_draw()

    def targets(self, size: tuple[int, int], depth_format: TextureFormat) -> SceneTarget:
        """The scene target of ``size``, made again where the size changed."""
        if self._scene is None or self._scene.size != size:
            self._scene = SceneTarget(self._device, size, depth_format, self.readable)
        return self._scene

    def resolve(self, commands: Frame, scene: SceneTarget, color: Optional[Texture] = None,
                motion: Optional[Texture] = None,
                glow: Optional[tuple[Texture, float]] = None) -> Optional[Texture]:
        """Record the resolve of the frame just drawn into ``scene``; the texture holding the image, or None where it
        failed.

        ``color`` is the frame's colour where a pass has corrected what the scene target holds, ``motion`` the texture
        the motion pass drew. ``glow`` is the target of the bloom's bright pass and its threshold, which the resolve
        writes where it can: :attr:`glowed` says whether it did.
        """
        self._resolve.begin(commands)
        self._resolve.glow, self._resolve.glowed = glow, None
        shown = self.driver.resolve(color if color is not None else scene.color, scene.depth, motion)
        return shown if isinstance(shown, Texture) else None

    @property
    def glowed(self) -> Optional[Texture]:
        """The target of the bloom's bright pass the last :meth:`resolve` wrote, None where it wrote none."""
        return self._resolve.glowed

    def start_timing(self, frame: Frame) -> None:
        """Stamp the start of the passes the controller of ``quality.adapt`` is given the time of, and take the readings
        that have arrived.

        The passes are the frame's colour passes, the screen-space passes and the resolve. A frame is timed where the
        last measurement has been read; a reading is a frame or two late and carries the scale its frame was drawn at. A
        device with no timestamp queries leaves the scale at ``quality.renderScale``. While the quality ladder runs it
        measures the frame and moves the scale itself.
        """
        self._timing = None
        if self.driver.dynamic is None or self.driver.governed or not self._planned:
            return
        if self._timer is None and not self._no_timer:
            self._timer = self._device.create_timer()
            if self._timer is None:
                self._no_timer = True
                self._note(
                    'dynamic-resolution',
                    'quality.adapt is off: the device has no timestamp queries, so the scale is quality.renderScale',
                )
        timer = self._timer
        if timer is None:
            return
        timer.poll()
        self.observe(timer)
        if timer.idle:
            frame.stamp(timer, 0)
            self._timing = float(self.driver.plan.effective_scale)

    def observe(self, timer: GpuTimer) -> None:
        """Give the controller the newest measurement of ``timer``, once, with the scale it was drawn at."""
        if timer.reading != self._readings and timer.milliseconds is not None:
            self._readings = timer.reading
            self.driver.observe_gpu(timer.milliseconds, float(timer.tag))

    def stop_timing(self, frame: Frame) -> None:
        """Stamp the end of the passes :meth:`start_timing` began, and have the measurement resolved with the scale they
        drew at.
        """
        if self._timing is not None and self._timer is not None:
            frame.stamp(self._timer, 1)
            frame.resolve(self._timer, self._timing)
        self._timing = None

    def converging(self) -> int:
        """The frames a camera that stays where it is still has to be drawn for."""
        return self.driver.frames_to_converge() if self._planned else 0

    def debug_textures(self) -> dict[str, Texture]:
        """The resolved history and, where the targets were made readable, the frame as it was drawn (``scene``) and its
        depth.

        For :mod:`~OpenGLContext.passes.device.debugtargets`.
        """
        found = dict(self._resolve.debug_textures())
        if self._scene is not None and self.readable:
            found.update({'scene': self._scene.color, 'scene-depth': self._scene.depth})
        return found

    def release(self) -> None:
        """Give back what the history holds."""
        self._resolve.release()
        self._scene = None


class _Camera:
    def __init__(self, platform: Any) -> None:
        self.frustum = getattr(platform, 'frustum', None)
        self.cuts = int(getattr(platform, 'cuts', 0))


class _View:
    """What :meth:`TemporalDriver.begin_draw` reads of a view: the camera's frustum and its world-to-clip matrix."""

    part = None

    def __init__(self, platform: Any, modelproj: np.ndarray) -> None:
        self.camera = _Camera(platform)
        self.modelproj = modelproj
