"""Composing a crowd's skeletons and joint palettes on the GPU.

Once skinning itself runs in the vertex shader, what a figure still costs the
CPU each frame is the arithmetic *behind* the pose: composing a local matrix
per joint, walking those into world space, and turning each skin's joints into
the palette the shader reads. It is the same short calculation for every joint
of every body -- which is the shape of work a GPU is for, and the shape a CPU
is worst at, because on a few dozen rows almost all of what a numpy call costs
is setting the call up.

:class:`GPUSkeleton` moves that half across. Per frame the only thing that
crosses the bus is the **pose** -- translation, rotation and scale per joint,
forty-eight bytes a joint -- and two compute dispatches turn it into palettes
written straight into the buffer the skinning shader already reads. Nothing
comes back: a read-back would cost more than the work saved.

**It is not always available, and never required.** Compute shaders are
``ARB_compute_shader`` (GL 4.3, exposed by many GL 3.3 drivers); where the
driver has neither, :class:`~OpenGLContext.character.crowd.Crowd` does the same
arithmetic in numpy and the two agree to single precision -- which is what the
palette is stored in either way. The CPU path stays the reference, and the test
for this one is that it matches it.

:class:`SkeletonCompute` is what the crowd talks to, and what the two implementations share: the packing of
skins and clips into the flat tables a compute shader reads.  :class:`GPUSkeleton` runs the GLSL compute
shaders of the shader directory; :class:`~OpenGLContext.character.webgpuskeleton.WebGPUSkeleton` runs the
Slang modules on a WebGPU or Vulkan device.  :func:`skeleton_for` chooses by the context's API.

Matrices keep the renderer's row-vector convention (``p * M``, ``world = local
* parent``). A GLSL ``mat4`` holds the transpose of such a matrix -- its
columns are the row-vector matrix's rows -- which is both why the shaders
multiply right to left and why a palette entry can be written to the buffer
without rearranging anything.
"""

from __future__ import annotations

import abc
import contextlib
import logging
from collections.abc import Sequence
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.render import programs, resources
from OpenGLContext.render.programs import MemoryBarrier
from OpenGLContext.render.device import BufferHint, BufferUsage
from OpenGLContext.scenegraph.skinning import RangedPalette, device_backend, ranges_for

log = logging.getLogger(__name__)

#: The palette ranges one dispatch writes, a row each of (figure, skin, mesh slot, palette base).
Targets = Sequence[tuple[int, int, int, int]] | np.ndarray

__all__ = ['GPUSkeleton', 'SkeletonCompute', 'compute_blend_is_enabled', 'compute_is_available',
           'compute_skeleton_is_enabled', 'pack_clips', 'pack_pose', 'pack_pose_rows', 'skeleton_for', 'Unpackable']

#: Where each buffer binds, matching the ``layout(binding = N)`` in the shaders.
POSE_BINDING = 0
HIERARCHY_BINDING = 1
WORLD_BINDING = 2
JOINTS_BINDING = 3
INVERSE_BIND_BINDING = 4
TARGETS_BINDING = 5
MESH_SLOTS_BINDING = 6
PALETTE_BINDING = 7

# The pose-blend pass binds its own ten buffers immediately before dispatching,
# so its indices need only be distinct within that program -- they are numbered
# from 1 rather than continuing past the other passes' so that the engine asks
# for ten binding points rather than seventeen. GL_MAX_SHADER_STORAGE_BUFFER_
# BINDINGS is 16 on drivers that are not generous, and a program declaring one
# past it fails to compile rather than degrading.
REST_BINDING = 1
CHANNEL_INDEX_BINDING = 2
CHANNELS_BINDING = 3
TIMES_BINDING = 4
VALUES_BINDING = 5
TRACKS_BINDING = 6
FIGURE_LAYERS_BINDING = 7
LAYERS_BINDING = 8
MASKS_BINDING = 9

#: Threads per work group; matches ``local_size_x`` in every shader here.
GROUP = 64

#: How a clip's interpolation is written for the shader.
_INTERPOLATION = {'STEP': 0, 'LINEAR': 1, 'CUBICSPLINE': 2}


def compute_blend_is_enabled() -> bool:
    """Whether to blend clips on the GPU too (``OPENGLCONTEXT_GPU_BLEND``).

    On by default where the skeletons are already being composed there. Off
    leaves the blend in numpy, which is the reference this one is held to.
    """
    from OpenGLContext import renderoptions
    return renderoptions.env_flag('OPENGLCONTEXT_GPU_BLEND', True)


def compute_skeleton_is_enabled() -> bool:
    """Whether to compose skeletons on the GPU (``OPENGLCONTEXT_GPU_SKELETON``).

    On by default where the driver has compute. Off keeps the numpy path, which
    is the reference the GPU one is measured against.
    """
    from OpenGLContext import renderoptions
    return renderoptions.env_flag('OPENGLCONTEXT_GPU_SKELETON', True)


def compute_is_available() -> bool:
    """Whether the current context can run a compute shader.

    Compute shaders and shader storage buffers are GL 4.3 and OpenGL ES 3.1
    features, and a driver may offer them to an older desktop context as
    extensions; :class:`RenderCapabilities` answers for each case, once for each
    context. With no context current it answers the baseline, and that answer is
    not kept.
    """
    try:
        from OpenGLContext.render.capabilities import RenderCapabilities
        device = RenderCapabilities.detect()
        return device.has('compute') and device.has('storage_buffers')
    except Exception as err:      # pragma: no cover - needs a driver that refuses
        log.info('compute-shader detection failed (%s); skeletons stay on the CPU',
                 err)
        return False


def skeleton_for(mode: Any, parents: np.ndarray, joints: int) -> Optional[tuple[SkeletonCompute, RangedPalette]]:
    """``(skeleton, palette)`` for the API of ``mode``'s context, or None where the crowd composes on the processor.

    ``palette`` is the context's joint palette, which the skeleton writes: ``JointPalette`` on GL and
    ``SkinPalette`` on WebGPU.  None where the switch is off (``OPENGLCONTEXT_GPU_SKELETON``), the API has
    no compute, there is no palette to write, or the skeleton could not be built.
    """
    if not compute_skeleton_is_enabled():
        return None
    backend = device_backend(mode)
    if backend is not None:
        make = getattr(backend, 'gpu_skeleton', None)
        return None if make is None else make(mode, parents, joints)
    if not compute_is_available():
        return None
    palette = ranges_for(mode)
    if palette is None:
        return None
    skeleton = GPUSkeleton(parents, joints)
    return (skeleton, palette) if skeleton.ok else None


def skeleton_batch(mode: Any) -> Any:
    """A context manager within which the crowds of ``mode``'s context dispatch their skeleton passes as one submission, where its API draws through a device; one that does nothing elsewhere."""
    backend = device_backend(mode)
    if mode is None or backend is None or getattr(backend, 'gpu_skeleton', None) is None or not compute_skeleton_is_enabled():
        return contextlib.nullcontext()
    from OpenGLContext.character.webgpuskeleton import dispatch_batch  # noqa: PLC0415 only a device's crowd needs it

    return dispatch_batch(mode)


class _Buffer:
    """One shader-storage buffer, grown rather than reallocated per frame."""

    __slots__ = ('buffer', 'binding')

    def __init__(self, binding: int) -> None:
        self.buffer = resources.create_buffer(BufferUsage.STORAGE, hint=BufferHint.DYNAMIC)
        self.binding = binding

    @property
    def name(self) -> int:
        """The GL name of the buffer."""
        return int(self.buffer.id)

    @property
    def capacity(self) -> int:
        """The bytes the buffer holds."""
        return int(self.buffer.size)

    def reserve(self, size: int) -> None:
        if size <= self.buffer.size:
            return
        self.buffer.replace(size=max(size, self.buffer.size * 2))

    def write(self, data: np.ndarray) -> None:
        raw = np.ascontiguousarray(data)
        self.reserve(raw.nbytes)
        self.buffer.write(raw)

    def bind(self) -> None:
        self.buffer.bind_base(self.binding)

    def release(self) -> None:
        try:
            self.buffer.delete()
        except Exception as err:
            log.debug('Deleting a skeleton buffer failed: %s', err)


def _same(had: tuple[np.ndarray, np.ndarray], now: tuple[np.ndarray, np.ndarray]) -> bool:
    """Whether a skin's slots and inverse binds are those already uploaded; the same arrays answer at once"""
    return all(a is b or np.array_equal(a, b) for a, b in zip(had, now))


class SkeletonCompute(abc.ABC):
    """What a crowd asks of the GPU's skeleton arithmetic, and the packing every implementation shares.

    The crowd describes the rig's skins and clips once, then each frame hands over a pose or the clips
    being played and the palette ranges to write.  An implementation keeps the tables where its compute
    shaders read them (:meth:`_upload`) and writes the palettes into the buffer of the joint palette its API
    owns.  :attr:`ok` is false where it could not be built, and the crowd then composes on the processor.
    """

    #: Whether :meth:`blend` applies additive layers; where it does not, a figure with one is blended on the processor.
    blends_additive = False

    def __init__(self, joints_per_figure: int) -> None:
        self.joints_per_figure = int(joints_per_figure)
        self.ok = False
        #: The ``(slots, inverse_bind)`` of each skin :meth:`describe_skins` last uploaded.
        self._described: Optional[list[tuple[np.ndarray, np.ndarray]]] = None
        self.skin_offsets: list[int] = []
        self.skin_counts: list[int] = []
        #: Clip name -> its index in the uploaded table, once the clips are
        #: described; empty until then, and empty is what says the blend has
        #: to stay on the processor.
        self.clip_index: dict[str, int] = {}
        #: The targets :meth:`_pack_targets` last packed, and what it made of them: a crowd hands the same list while its ranges stand.
        self._packed: Optional[tuple[Targets, tuple[np.ndarray, np.ndarray, int], tuple[list[int], list[int]]]] = None

    @abc.abstractmethod
    def _upload(self, name: str, data: np.ndarray) -> None:
        """Keep ``data`` as the table ``name`` (``joints``, ``inverse_bind``, ``channel_index``, ``channels``,
        ``times``, ``values`` or ``rest``), where the shaders read it."""

    @abc.abstractmethod
    def _blend_ready(self) -> bool:
        """Whether this skeleton has a blend to describe clips for."""

    @abc.abstractmethod
    def blend(self, tracks: Any, layers: Any, spans: Any,
              masks: Optional[np.ndarray] = None) -> bool:
        """Sample and blend every figure's clips into the pose buffer.

        ``tracks`` is every ``(clip, time, weight, reference)`` being played, run
        together; ``layers`` is ``(first track, track count, mask, weight)``
        for each layer, in the order they are applied, the count negative for an
        additive layer (:attr:`blends_additive`), whose tracks are taken as their
        difference from the ``reference`` time; ``spans`` says which
        layers belong to each figure. ``masks`` is a bit per joint per distinct
        mask, one row a mask. False where there is nothing to blend from.
        """

    @abc.abstractmethod
    def run(self, pose: Optional[tuple[np.ndarray, np.ndarray, np.ndarray]],
            targets: Targets,
            palette_buffer: Any, count: int = 0) -> bool:
        """Compose ``pose`` (or the pose :meth:`blend` left) into every named skin's palette. False if it could not.

        ``targets`` is one ``(figure, skin, mesh slot, palette base)`` per palette
        range to write, the mesh slot being the rig slot of the skinned mesh's node,
        or -1 (a figure has one per skinned mesh), and
        ``palette_buffer`` is the buffer of the joint palette the skinning shader reads.
        """

    @abc.abstractmethod
    def release(self) -> None:
        """Let go of the programs and buffers; the owning context is current."""

    def join_key(self) -> Any:
        """What skeletons whose figures one :class:`Player` can pose have in common: this skeleton alone, where an implementation joins none."""
        return self

    def player(self, parts: Sequence[tuple['SkeletonCompute', Any, np.ndarray]]) -> Optional['Player']:
        """A :class:`Player` of ``parts``, each ``(skeleton, play tables, targets)`` with the skeletons of one :meth:`join_key`, this one's;
        None where they cannot be posed together."""
        if len(parts) != 1:
            return None
        return Player(*parts[0])

    def describe_skins(self, plans: Sequence[tuple[np.ndarray, np.ndarray]]) -> None:
        """Say which rig slots each skin's joints sit in, and their inverse binds.

        Asked again with the same arrays, or arrays equal to the ones uploaded, it uploads
        nothing; a rig whose slots or inverse binds differ is uploaded afresh.
        """
        if self._described is not None and len(self._described) == len(plans) and all(
                _same(had, now) for had, now in zip(self._described, plans)):
            return
        self._described = [(slots, inverse_bind) for slots, inverse_bind in plans]
        self.skin_offsets = []
        slot_runs: list[np.ndarray] = []
        bind_runs: list[np.ndarray] = []
        offset = 0
        for slots, inverse_bind in plans:
            self.skin_offsets.append(offset)
            slot_runs.append(np.ascontiguousarray(slots, dtype=np.int32))
            bind_runs.append(np.ascontiguousarray(inverse_bind, dtype=np.float32))
            offset += len(slots)
        self.skin_counts = [len(s) for s in slot_runs]
        empty_slots = np.zeros(0, dtype=np.int32)
        empty_bind = np.zeros((0, 4, 4), dtype=np.float32)
        self._upload('joints', np.concatenate(slot_runs) if slot_runs else empty_slots)
        self._upload('inverse_bind', np.concatenate(bind_runs) if bind_runs else empty_bind)

    def describe_clips(self, samplers: Sequence[Any], rest: Any) -> bool:
        """Upload every clip of the build, and where the model rests.

        One call per rig: the clips of a document do not change. Returns
        whether they could be uploaded -- a clip carrying anything the shader
        does not read (morph weights) leaves the blend on the processor rather
        than being half-done here.
        """
        if not self._blend_ready():
            return False
        if self.clip_index:
            return True
        try:
            table = pack_clips(samplers, self.joints_per_figure)
        except Unpackable as err:
            log.info('clips stay on the processor: %s', err)
            return False
        index, channels, times, values, names = table
        self._upload('channel_index', index)
        self._upload('channels', channels)
        self._upload('times', times)
        self._upload('values', values)
        self._upload('rest', pack_pose_rows(rest))
        self.clip_index = names
        return True

    def mask_words(self) -> int:
        """How many 32-bit words a mask over this rig's joints takes."""
        return (self.joints_per_figure + 31) // 32

    def _pack_targets(self, targets: Targets
                      ) -> tuple[np.ndarray, np.ndarray, int]:
        """The targets as rows of ``(figure, first joint, joint count, palette base)``, each mesh's rig slot, and the widest skin's joint count.

        The same list as the last call's, with the skins as they were described, is answered from what that call made.
        """
        if isinstance(targets, np.ndarray):
            # Rows a caller keeps as an array are packed as arrays: the figure, the skin's first joint and count, the base.
            skins = targets[:, 1]
            offsets, counts = np.asarray(self.skin_offsets, dtype=np.int32), np.asarray(self.skin_counts, dtype=np.int32)
            packed = np.stack([targets[:, 0], offsets[skins], counts[skins], targets[:, 3]], axis=1).astype(np.int32)
            return packed, np.ascontiguousarray(targets[:, 2], dtype=np.int32), int(counts[np.unique(skins)].max(initial=1))
        held = self._packed
        if held is not None and held[0] is targets and held[2] == (self.skin_offsets, self.skin_counts):
            return held[1]
        table = np.empty((len(targets), 4), dtype=np.int32)
        mesh_slots = np.empty(len(targets), dtype=np.int32)
        widest = 1
        for row, (figure, skin, mesh_slot, base) in enumerate(targets):
            table[row] = (figure, self.skin_offsets[skin],
                          self.skin_counts[skin], base)
            mesh_slots[row] = mesh_slot
            widest = max(widest, self.skin_counts[skin])
        made = (table, mesh_slots, widest)
        self._packed = (targets, made, (list(self.skin_offsets), list(self.skin_counts)))
        return made


def runs(first: np.ndarray, count: np.ndarray) -> np.ndarray:
    """The indices of the runs of ``count`` rows beginning at ``first``, end to end."""
    return cast('np.ndarray', np.repeat(first - (np.cumsum(count) - count), count) + np.arange(int(count.sum())))


class Player:
    """The figures of one skeleton's play tables, any of which :meth:`pose` poses.

    ``tables`` are the :class:`~OpenGLContext.character.crowd.PlayTables` of the figures and ``targets`` their ``(K, 4)`` rows of ``(figure,
    skin, mesh slot, palette base)``, in the order of the figures.  :attr:`tracks` and :attr:`layers` are the tables' arrays, which the caller
    writes the times and weights of a frame into.
    """

    def __init__(self, skeleton: SkeletonCompute, tables: Any, targets: np.ndarray) -> None:
        self.skeleton = skeleton
        self.tracks: np.ndarray = tables.tracks
        self.layers: np.ndarray = tables.layers
        self.spans: np.ndarray = tables.spans
        self.masks: Optional[np.ndarray] = tables.masks
        self.targets = targets
        #: How many rows of the targets are each figure's, and where they begin.
        self.count = np.bincount(targets[:, 0], minlength=len(self.spans)).astype(np.intp)
        self.first = np.cumsum(self.count) - self.count

    def pose(self, figures: np.ndarray, palette_buffer: Any) -> Optional[np.ndarray]:
        """Blend and skin the figures ``figures`` (places in the tables) into ``palette_buffer``; the first joint of each range written, or
        None where the device did not."""
        counts = self.count[figures]
        targets: np.ndarray = self.targets[runs(self.first[figures], counts)]
        targets[:, 0] = np.repeat(np.arange(len(figures)), counts)
        bases: np.ndarray = targets[:, 3]
        skeleton = self.skeleton
        if not (len(targets) and skeleton.blend(self.tracks, self.layers, self.spans[figures], self.masks)
                and skeleton.run(None, targets, palette_buffer, count=len(figures))):
            return None
        return bases


class GPUSkeleton(SkeletonCompute):
    """The skeleton and palette arithmetic of one crowd, run by GLSL compute shaders.

    Built for one rig layout and reused; :meth:`run` takes a frame's poses and
    the skins to write, and leaves the palettes on the GPU.
    """

    def __init__(self, parents: np.ndarray, joints_per_figure: int) -> None:
        super().__init__(joints_per_figure)
        self._programs: dict[str, int] = {}
        self._buffers: dict[str, _Buffer] = {}
        self.ok = self._build(parents)

    # -- setting up --------------------------------------------------------
    def _build(self, parents: np.ndarray) -> bool:
        try:
            self._programs['world'] = _compile('skeleton_world.comp')
            self._programs['palette'] = _compile('skeleton_palette.comp')
            if compute_blend_is_enabled():
                self._programs['blend'] = _compile('pose_blend.comp')
            for name, binding in (
                    ('pose', POSE_BINDING), ('hierarchy', HIERARCHY_BINDING),
                    ('world', WORLD_BINDING), ('joints', JOINTS_BINDING),
                    ('inverse_bind', INVERSE_BIND_BINDING),
                    ('targets', TARGETS_BINDING),
                    ('mesh_slots', MESH_SLOTS_BINDING),
                    ('rest', REST_BINDING),
                    ('channel_index', CHANNEL_INDEX_BINDING),
                    ('channels', CHANNELS_BINDING), ('times', TIMES_BINDING),
                    ('values', VALUES_BINDING), ('tracks', TRACKS_BINDING),
                    ('figure_layers', FIGURE_LAYERS_BINDING),
                    ('layers', LAYERS_BINDING), ('masks', MASKS_BINDING)):
                self._buffers[name] = _Buffer(binding)
            self._buffers['hierarchy'].write(
                np.ascontiguousarray(parents, dtype=np.int32))
        except Exception as err:
            log.warning('GPU skeleton unavailable (%s); staying on the CPU', err)
            self.release()
            return False
        return True

    def _upload(self, name: str, data: np.ndarray) -> None:
        self._buffers[name].write(data)

    def _blend_ready(self) -> bool:
        return 'blend' in self._programs

    def blend(self, tracks: Any, layers: Any, spans: Any,
              masks: Optional[np.ndarray] = None) -> bool:
        if not self.clip_index or 'blend' not in self._programs:
            return False
        count = len(spans)
        joints = self.joints_per_figure
        played = np.zeros((max(len(tracks), 1), 4), dtype=np.float32)
        if len(tracks):
            played[:len(tracks)] = tracks
        stack = np.zeros((max(len(layers), 1), 4), dtype=np.float32)
        if len(layers):
            stack[:len(layers)] = layers
        ranges = np.zeros((count, 4), dtype=np.int32)
        if count:
            ranges[:, :2] = spans
        words = self.mask_words()
        if masks is None or not len(masks):
            masks = np.zeros((1, words), dtype=np.uint32)
        self._buffers['tracks'].write(played)
        self._buffers['layers'].write(stack)
        self._buffers['figure_layers'].write(ranges)
        self._buffers['masks'].write(np.ascontiguousarray(masks, dtype=np.uint32))
        self._buffers['pose'].reserve(count * joints * 3 * 16)
        for name in ('pose', 'rest', 'channel_index', 'channels', 'times',
                     'values', 'tracks', 'figure_layers', 'layers', 'masks'):
            self._buffers[name].bind()
        program = self._programs['blend']
        programs.use_program(program)
        _dispatch_values(jointsPerFigure=joints, figures=count, maskStride=words)
        programs.dispatch_compute((count * joints + GROUP - 1) // GROUP)
        programs.memory_barrier(MemoryBarrier.STORAGE_BUFFER)
        programs.use_program(0)
        return True

    # -- the frame ---------------------------------------------------------
    def run(self, pose: Optional[tuple[np.ndarray, np.ndarray, np.ndarray]],
            targets: Targets,
            palette_buffer: Any, count: int = 0) -> bool:
        if not self.ok or not len(targets):
            return False
        joints = self.joints_per_figure
        if pose is not None:
            count = len(pose[0])
            self._buffers['pose'].write(pack_pose(pose))
        elif not count:
            return False
        self._buffers['world'].reserve(count * joints * 64)
        for name in ('pose', 'hierarchy', 'world'):
            self._buffers[name].bind()
        programs.use_program(self._programs['world'])
        _dispatch_values(jointsPerFigure=joints, figures=count)
        programs.dispatch_compute((count * joints + GROUP - 1) // GROUP)
        programs.memory_barrier(MemoryBarrier.STORAGE_BUFFER)

        table, mesh_slots, widest = self._pack_targets(targets)
        self._buffers['targets'].write(table)
        self._buffers['mesh_slots'].write(mesh_slots)
        for name in ('world', 'joints', 'inverse_bind', 'targets', 'mesh_slots'):
            self._buffers[name].bind()
        resources.bind_buffer_base(BufferUsage.STORAGE, PALETTE_BINDING, palette_buffer)
        programs.use_program(self._programs['palette'])
        _dispatch_values(jointsPerFigure=joints, targetCount=len(targets), jointsPerTarget=widest)
        total = len(targets) * widest
        programs.dispatch_compute((total + GROUP - 1) // GROUP)
        programs.memory_barrier(MemoryBarrier.STORAGE_BUFFER)
        programs.use_program(0)
        return True

    def release(self) -> None:
        """Delete the programs and buffers. Needs the owning context current."""
        for program in self._programs.values():
            try:
                programs.delete_program(program)
            except Exception:
                pass
        self._programs = {}
        for buffer in self._buffers.values():
            buffer.release()
        self._buffers = {}
        self.ok = False


class Unpackable(Exception):
    """A clip carries something the blend shader does not read."""


def pack_clips(samplers: Sequence[Any], joints: int) -> tuple:
    """Every clip as the flat tables the blend shader indexes.

    ``channelOf[(clip * joints + slot) * 3 + path]`` names a channel, or -1
    where that clip leaves the joint where it rests. A channel is where its
    keys start and how many, so the shader searches the times it owns and
    nothing else.
    """
    index = np.full((len(samplers), joints, 3), -1, dtype=np.int32)
    channels: list[tuple[int, int, int, int]] = []
    times: list[np.ndarray] = []
    values: list[np.ndarray] = []
    names: dict[str, int] = {}
    keys = 0
    rows = 0
    for clip, sampler in enumerate(samplers):
        if sampler._weights:
            raise Unpackable('%s drives morph weights' % sampler.name)
        names[sampler.name] = clip
        for path, store in enumerate(
                (sampler._paths['translation'], sampler._paths['rotation'],
                 sampler._paths['scale'])):
            for row, slot in enumerate(store.slots):
                channel = _channel_for(store, row)
                if channel is None:
                    continue
                grid, key_values, interpolation = channel
                channels.append((len(grid), keys, rows,
                                 _INTERPOLATION.get(interpolation, 1)))
                index[clip, int(slot), path] = len(channels) - 1
                times.append(np.asarray(grid, dtype=np.float32))
                values.append(_widen4(key_values))
                keys += len(grid)
                rows += len(key_values)
    if not channels:
        raise Unpackable('no channel could be packed')
    return (index.reshape(-1), np.asarray(channels, dtype=np.int32),
            np.concatenate(times), np.concatenate(values), names)


def _channel_for(store: Any, row: int) -> Optional[tuple]:
    """One channel of one path as (times, values, interpolation).

    A channel that holds one value throughout is written as a single key, which
    is what it is: the shader then finds no segment and reads it straight.
    """
    for block in store.blocks:
        where = np.flatnonzero(block.rows == row)
        if len(where):
            return (block.times, block.values[int(where[0])], block.interpolation)
    constant = np.flatnonzero(store.constant_rows == row)
    if len(constant):
        return (np.zeros(1), store.constant[int(constant[0])].reshape(1, -1),
                'STEP')
    if not len(store.blocks) and row < len(store.constant):
        return (np.zeros(1), store.constant[row].reshape(1, -1), 'STEP')
    return None


def _widen4(values: np.ndarray) -> np.ndarray:
    """Key values as vec4 rows, whatever width the path is."""
    array = np.asarray(values, dtype=np.float32).reshape(len(values), -1)
    out = np.zeros((len(array), 4), dtype=np.float32)
    out[:, :array.shape[1]] = array[:, :4]
    return out


def pack_pose_rows(rest: tuple[np.ndarray, np.ndarray, np.ndarray]) -> np.ndarray:
    """``(N, 3, 4)`` float32: where each joint rests."""
    translation, rotation, scale = rest
    packed = np.zeros((len(translation), 3, 4), dtype=np.float32)
    packed[:, 0, :3] = translation
    packed[:, 1, :] = rotation
    packed[:, 2, :3] = scale
    return packed


def pack_pose(pose: tuple[np.ndarray, np.ndarray, np.ndarray]) -> np.ndarray:
    """``(F, N, 3, 4)`` float32: translation, rotation and scale per joint."""
    translation, rotation, scale = pose
    count, joints = translation.shape[0], translation.shape[1]
    packed = np.zeros((count, joints, 3, 4), dtype=np.float32)
    packed[:, :, 0, :3] = translation
    packed[:, :, 1, :] = rotation
    packed[:, :, 2, :3] = scale
    return packed


def _compile(name: str) -> int:
    """Compile and link one compute shader from the shader directory."""
    from OpenGLContext.passes.shadersource import preprocess_shader
    return programs.build_program(compute=preprocess_shader(name), label=name).id


#: Dispatches a frame may make before the block's ring starts over.
_RING_RECORDS = 16


def _dispatch_values(**values: int) -> None:
    """Give the next dispatch ``values`` (``SkeletonBlock`` members by name); the others are what the last gave."""
    from OpenGLContext.render import blocks, uniforms
    state = uniforms.shared_blocks().state(blocks.SKELETON, _RING_RECORDS)
    for name, value in values.items():
        state.set(name, int(value))
    state.commit()
