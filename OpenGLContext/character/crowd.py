"""Many figures of one build, posed together rather than one at a time.

A figure's pose is a few dozen rows of arithmetic -- sample the clips, blend
them, compose the skeleton, build the joint matrices -- and on a few dozen rows
almost all of what a numpy call costs is setting the call up. Posing two
hundred and fifty figures one at a time therefore costs two hundred and fifty
times that set-up and barely more arithmetic than posing one.

:class:`Crowd` does the same work for every figure it holds in one pass over
arrays with a figure axis on them. Figures that are doing *the same kind of
thing* -- the same layers, the same masks, the same clips, whatever their
weights and wherever their clocks stand -- are gathered into a group and
answered together; a figure doing something no other figure is doing forms a
group of one and costs what it always did::

    crowd = Crowd()
    for model in cast:
        crowd.add(model)
    ...
    crowd.update(dt)          # once a frame, instead of model.update(dt)

**One build.** Every figure in a crowd must come from one loaded document, so
that a joint means the same joint in all of them. :meth:`add` checks it and
refuses a figure whose skeleton is laid out differently.

**Not every figure need be posed every frame.** ``budget`` caps how many are
brought up to date in one frame and the rest hold the pose they have, taken in
turn so none is starved; a figure's ``rate`` asks for it less often than that
again. A body far enough away that a tenth of a second of its animation is
invisible does not need sixty of them a second, and what is saved is the
largest single lever a crowd has.
"""

from __future__ import annotations

import logging
import operator
from collections.abc import Iterable, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.character.clip import ClipSampler
from OpenGLContext.character.mixer import AnimationMixer, _PATHS
from OpenGLContext.character.rig import Rig, compose_local
from OpenGLContext.loaders.gltf.animation import (
    quat_conjugate_rows, quat_multiply_rows, quat_slerp_rows,
    quat_xyzw_to_vrml_rows,
)

log = logging.getLogger(__name__)

__all__ = ['Crowd', 'JoinedCrowds', 'Member', 'PlayTables']


class Member:
    """One figure in a crowd: its mixer, and how often it wants posing."""

    __slots__ = ('mixer', 'rate', '_due', '_group')

    def __init__(self, mixer: AnimationMixer, rate: float = 0.0) -> None:
        self.mixer = mixer
        #: Poses per second this figure asks for, or 0 for every frame. A
        #: distance-based scheduler writes this; nothing else reads it.
        self.rate = float(rate)
        self._due = 0.0
        self._group: Any = None


class _Targets(NamedTuple):
    """The palette ranges a group's meshes were found to read, with the group, the palette and its stamp, the meshes that hold them, and the
    first joint of each range."""

    group: list[Member]
    palette: Any
    stamp: Optional[int]
    meshes: list[Any]
    targets: list[tuple]
    bases: np.ndarray


class PlayTables(NamedTuple):
    """What figures play, as the tables the device's blend reads (:meth:`Crowd.play_tables`), with the track and layer each row was made from.

    ``tracks`` is ``(T, 4)`` float32 rows of ``(clip, time, weight, reference)``, where ``reference`` is the time an additive layer's
    difference is taken from and 0 on other layers; ``layers`` ``(L, 4)`` float32 rows of ``(first track, tracks, mask, weight)``, with the
    number of tracks negative for an additive layer; ``spans`` ``(N, 2)`` int32 rows of ``(first layer, layers)``, one for each figure in order, and ``masks`` the joint bits of each
    mask a layer names, or None.  ``track_of`` and ``layer_of`` are the :class:`~OpenGLContext.character.mixer.Track` and
    :class:`~OpenGLContext.character.mixer.Layer` of each row of ``tracks`` and ``layers``.
    """

    tracks: np.ndarray
    layers: np.ndarray
    spans: np.ndarray
    masks: Optional[np.ndarray]
    track_of: list[Any]
    layer_of: list[Any]


_COMPUTED = operator.attrgetter('skin_is_computed')
_MESHES = operator.attrgetter('meshes')


class Crowd:
    """Every figure of one build, posed in one pass over arrays."""

    #: Frames between refreshes of the CPU-side joint matrices when a compute
    #: shader is doing the per-frame work. Those matrices are what a mesh's
    #: bounds are worked out from, and bounds move slowly enough that ten times
    #: a second is plenty for culling and for what reads a scene's extent.
    BOUNDS_INTERVAL = 6

    def __init__(self, compute: bool = True) -> None:
        #: Whether to compose skeletons and palettes on the GPU where the
        #: driver allows it. Off keeps everything in numpy, which is the
        #: reference the GPU path is held to.
        self.compute = bool(compute)
        self._skeleton: Any = None
        #: The joint palette the skeleton writes, once it is built.
        self._palette: Any = None
        self._skeleton_tried = False
        self._frame = 0
        self.members: list[Member] = []
        self._by_mixer: dict[AnimationMixer, Member] = {}
        self._layout: Optional[Rig] = None
        #: Runs of arithmetic the last :meth:`update` took -- one per set of
        #: figures doing the same kind of thing, or one where a compute shader
        #: blended every figure together. It is what says whether a
        #: crowd is gathering: a hundred and fifty figures in three runs costs
        #: three set-ups, and in a hundred and fifty runs costs a hundred and
        #: fifty of them.
        self.groups = 0
        #: One sampler per clip *name*, shared by every figure: the figures are
        #: separate scenegraphs over one document, so their clips are separate
        #: objects holding the same keyframes, and regrouping them once is
        #: enough for all of them.
        self._samplers: dict[str, ClipSampler] = {}
        self._turn = 0
        self._bounds = True
        self._together_pause = 0
        #: Where each mesh of the last group the GPU skinned reads its joints, with what that was found under (:meth:`_palette_targets`).
        self._targets: Optional[_Targets] = None
        #: The bits of each layer mask over the crowd's rig, by the mask and the words they fill.
        self._mask_bits: dict[Any, np.ndarray] = {}

    # -- membership --------------------------------------------------------
    def add(self, figure: Any, rate: float = 0.0) -> Member:
        """Take a :class:`~OpenGLContext.character.model.CharacterModel` or a
        mixer into the crowd, and stop it being posed on its own."""
        mixer = getattr(figure, 'mixer', figure)
        if self._layout is None:
            self._layout = mixer.rig
        elif not self._matches(mixer.rig):
            raise ValueError(
                'a crowd holds figures of one build; this one\'s skeleton is '
                'laid out differently (%d joints against %d)'
                % (mixer.rig.n, self._layout.n))
        member = Member(mixer, rate=rate)
        self.members.append(member)
        self._by_mixer[mixer] = member
        return member

    def remove(self, figure: Any) -> None:
        """Take a figure out of the crowd; it poses on its own again.

        Its meshes draw the matrices they are given from then on, whatever a
        compute shader last wrote into their palette ranges.
        """
        mixer = getattr(figure, 'mixer', figure)
        member = self._by_mixer.pop(mixer, None)
        if member is not None:
            self.members.remove(member)
            for skin, _slots, _bind, _mesh in mixer._skin_plans:
                for mesh in skin.meshes:
                    mesh.release_skin_palette()
        if not self.members:
            self._layout = None
            self._mask_bits.clear()

    def _matches(self, rig: Rig) -> bool:
        layout = self._layout
        return (layout is not None and rig.n == layout.n
                and np.array_equal(rig.indices, layout.indices))

    def __len__(self) -> int:
        return len(self.members)

    # -- the frame ---------------------------------------------------------
    def update(self, dt: float, budget: Optional[int] = None,
               mode: Any = None,
               members: Optional[Iterable[Member]] = None,
               bounds: Optional[bool] = None) -> int:
        """Advance every figure's clocks and pose the ones that are due.

        Returns how many figures were posed. Clocks always move -- a figure
        posed every third frame is still where its clip says it is when its
        turn comes -- so what a budget or a rate saves is the pose, not the
        playback.

        ``members`` names the figures to pose and advance, and no others are
        visited: a caller that decides which figures are due itself (see
        :class:`~OpenGLContext.character.population.Population`) pays for
        those figures alone, and ``budget`` and the members' ``rate`` are not
        read.

        ``bounds`` says whether the CPU-side joint matrices, which a mesh's
        bounds are worked out from, are refreshed by this update when a
        compute shader poses the figures; None refreshes them every
        :attr:`BOUNDS_INTERVAL` updates.
        """
        step = max(0.0, float(dt))
        self._frame += 1
        self._mode = mode
        self._bounds = self._frame % self.BOUNDS_INTERVAL == 1 if bounds is None else bool(bounds)
        due: list[Member] = []
        if members is not None:
            due = list(members)
            for member in due:
                for layer in member.mixer.layers:
                    layer._settle(step)
        else:
            for member in self.members:
                for layer in member.mixer.layers:
                    layer._settle(step)
                if self._is_due(member, step):
                    due.append(member)
            if budget is not None and len(due) > budget:
                due = self._take_turns(due, budget)
        groups = self._groups(due)
        self.groups = len(groups)
        if len(groups) > 1 and self._blend_together(due):
            self.groups = 1
            return len(due)
        for group in groups.values():
            self._pose_group(group)
        return len(due)

    #: Updates a crowd that could not be blended in one pass goes on before it tries again.
    TOGETHER_PAUSE = 30

    def _blend_together(self, due: list[Member]) -> bool:
        """Blend and skin every figure of ``due`` on the device in one pass, whatever each is playing; False where that is not so.

        The blend shader reads each figure's layers and tracks from tables, so figures doing different things (a walker and a figure that is
        standing, a figure with a layer of its own) need not be posed in sets that do the same: a set costs the tables' writes, a
        compute pass and a submission.  A figure whose joints the scenegraph reads is posed in a set of its own, where those joints are
        written for the figures that do the same.
        """
        if self._bounds:
            return False
        if self._together_pause > 0:
            self._together_pause -= 1
            return False
        if any(len(member.mixer.writable_slots()) for member in due) or not self._blend_on_gpu(due, read_joints=False):
            self._together_pause = self.TOGETHER_PAUSE
            return False
        return True

    def _is_due(self, member: Member, dt: float) -> bool:
        if member.rate <= 0:
            return True
        member._due -= dt
        if member._due > 0:
            return False
        member._due += 1.0 / member.rate
        if member._due <= 0:            # a rate faster than the frame rate
            member._due = 0.0
        return True

    def _take_turns(self, due: list[Member], budget: int) -> list[Member]:
        """The next ``budget`` figures, starting where the last frame stopped."""
        count = len(due)
        start = self._turn % count
        self._turn = (start + budget) % count
        ordered = due[start:] + due[:start]
        return ordered[:budget]

    # -- grouping ----------------------------------------------------------
    def _groups(self, due: Iterable[Member]) -> dict[Any, list[Member]]:
        """Figures doing the same kind of thing, gathered under one key."""
        groups: dict[Any, list[Member]] = {}
        for member in due:
            groups.setdefault(self._signature(member.mixer), []).append(member)
        return groups

    @staticmethod
    def _signature(mixer: AnimationMixer) -> Any:
        """What makes two figures poseable by the same run of arithmetic.

        The shape of the work, not what it is being done to: which layers are
        contributing, how many clips are on each, what each is masked to, and
        whether it is additive. Weights, clocks and *which* clips are read into
        arrays afterwards -- a figure running and a figure walking blend the
        same way and belong in one run, and only the sampling itself has to
        know they are different clips.
        """
        parts = []
        for index, layer in enumerate(mixer.layers):
            tracks = sum(1 for track in layer.tracks if track.weight > 0)
            if not tracks or not layer.weight:
                continue
            parts.append((index, layer.mask, layer.additive, tracks))
        return tuple(parts)

    # -- posing ------------------------------------------------------------
    def _pose_group(self, group: list[Member]) -> None:
        """Pose every figure of one group, then skin and write each of them."""
        layout = self._layout
        assert layout is not None
        count = len(group)
        # A frame that owes nobody a bounds refresh, for figures playing plain
        # clips with nothing hung on them, never needs the pose on this side at
        # all: the whole chain from keyframes to joint palette runs on the GPU.
        if not self._bounds and self._blend_on_gpu(group):
            return
        if self._has_morph_weights(group):
            # Morph weights are per mesh and of no fixed width, so a figure
            # whose clips drive them is posed on its own rather than bending
            # the group's arrays around it.
            for member in group:
                member.mixer.apply()
            return
        translation = np.repeat(layout.rest_translation[None], count, axis=0)
        rotation = np.repeat(layout.rest_rotation[None], count, axis=0)
        scale = np.repeat(layout.rest_scale[None], count, axis=0)
        pose = (translation, rotation, scale)
        first = group[0].mixer
        for index, layer in enumerate(first.layers):
            tracks = [track for track in layer.tracks if track.weight > 0]
            if not tracks or not layer.weight:
                continue
            if self._plain(group, index, len(tracks)):
                self._lay_layer(group, index, pose)
            else:
                self._apply_layer(group, index, len(tracks), pose)
        if not self._skin_on_gpu(group, pose):
            self._skin_group(group, pose)
        self._write_group(group, pose)

    @staticmethod
    def _has_morph_weights(group: list[Member]) -> bool:
        for member in group:
            for layer in member.mixer.layers:
                for track in layer.tracks:
                    if member.mixer._sampler(track.clip)._weights:
                        return True
        return False

    @staticmethod
    def _plain(group: list[Member], index: int, tracks: int) -> bool:
        """Whether this layer is one clip at full weight with nothing masked.

        Which is what a figure is doing nearly all of the time -- a cross-fade
        is a fifth of a second and the walking is the rest -- and it needs no
        blend at all: the clip's values *are* the pose for the joints it moves.

        A group is gathered by the shape of the work and not by the weights, so
        the weights are the group's own figure by figure: one member part way
        through a fade is enough to make the whole group take the blend.
        """
        if tracks != 1:
            return False
        first = group[0].mixer.layers[index]
        if first.additive or first.mask is not None:
            return False
        return all(member.mixer.layers[index].weight == 1.0
                   and member.mixer.layers[index].tracks[0].weight >= 1.0
                   for member in group)

    def _lay_layer(self, group: list[Member], index: int,
                   pose: tuple[np.ndarray, ...],
                   restriction: Optional["_Restriction"] = None) -> None:
        """Write one clip straight into the pose, for every figure at once.

        ``restriction`` narrows it to a few joints, for a pose being worked out
        only where the scenegraph reads it.
        """
        picked = [self._track(member, index, 0) for member in group]
        by_clip: dict[str, list[tuple[int, Any]]] = {}
        for row, track in enumerate(picked):
            by_clip.setdefault(track.clip.name, []).append((row, track))
        for entries in by_clip.values():
            rows = np.asarray([row for row, _ in entries], dtype=np.intp)
            sampler = self._sampler(entries[0][1].clip)
            if restriction is not None:
                sampler = restriction.narrow(sampler)
            times = np.asarray([t.time for _, t in entries], dtype='d')
            sampled = sampler.sample_many(times)
            for path_index in range(len(_PATHS)):
                slots = (sampler.slots_translation, sampler.slots_rotation,
                         sampler.slots_scale)[path_index]
                if len(slots):
                    pose[path_index][np.ix_(rows, slots)] = sampled[path_index]

    def _apply_layer(self, group: list[Member], index: int, tracks: int,
                     pose: tuple[np.ndarray, ...],
                     restriction: Optional["_Restriction"] = None) -> None:
        """Blend one layer of every figure of the group over the pose so far.

        ``restriction`` narrows the whole run to a few joints -- the ones
        something outside the rig reads -- so a figure whose pose is being
        worked out on the GPU can still have those joints written here without
        paying for the skeleton it is not asking about.
        """
        layout = self._layout
        assert layout is not None
        count = len(group)
        first = group[0].mixer.layers[index]
        mask = first.slot_mask(layout)
        additive = first.additive
        joints = layout.n if restriction is None else len(restriction.slots)
        if mask is not None and restriction is not None:
            # The layer's mask is over the whole skeleton; a narrowed run reads
            # it by the joint's place in the narrowed set, not by its slot.
            mask = mask[restriction.slots]
        blends = [_GroupBlend(count, joints, width,
                              rotation=(path == 'rotation' and not additive))
                  for path, width in _PATHS]
        for position in range(tracks):
            picked = [self._track(member, index, position) for member in group]
            # One sampling call per distinct clip, whatever the figures are
            # playing; everything after it is the same arithmetic for all of
            # them, so the blend below runs once over the whole group.
            by_clip: dict[str, list[tuple[int, Any]]] = {}
            for row, track in enumerate(picked):
                by_clip.setdefault(track.clip.name, []).append((row, track))
            for entries in by_clip.values():
                rows = np.asarray([row for row, _ in entries], dtype=np.intp)
                sampler = self._sampler(entries[0][1].clip)
                if restriction is not None:
                    sampler = restriction.narrow(sampler)
                times = np.asarray([t.time for _, t in entries], dtype='d')
                weights = np.asarray([t.weight for _, t in entries], dtype='d')
                sampled = sampler.sample_many(times)
                base = (sampler.sample_many([t.reference for _, t in entries])
                        if additive else None)
                for path_index, (path, _width) in enumerate(_PATHS):
                    slots = (sampler.slots_translation, sampler.slots_rotation,
                             sampler.slots_scale)[path_index]
                    if not len(slots):
                        continue
                    values = sampled[path_index]
                    if base is not None:
                        values = _delta_group(path, values, base[path_index])
                    if mask is not None:
                        keep = mask[slots]
                        slots, values = slots[keep], values[:, keep]
                    blends[path_index].add(slots, values, weights, rows)
        layer_weight = np.asarray(
            [member.mixer.layers[index].weight for member in group], dtype='d')
        for path_index, (path, _width) in enumerate(_PATHS):
            blends[path_index].combine(path, pose[path_index], layer_weight,
                                       additive)

    @staticmethod
    def _track(member: Member, layer: int, position: int) -> Any:
        return [track for track in member.mixer.layers[layer].tracks
                if track.weight > 0][position]

    def _sampler(self, clip: Any) -> ClipSampler:
        """The regrouped form of a clip, shared across the whole crowd."""
        found = self._samplers.get(clip.name)
        if found is None:
            layout = self._layout
            assert layout is not None, 'a crowd samples only for figures it holds'
            found = ClipSampler(clip, layout)
            self._samplers[clip.name] = found
        return found

    # -- the same work, on the GPU ----------------------------------------
    def _skin_on_gpu(self, group: list[Member],
                     pose: tuple[np.ndarray, ...]) -> bool:
        """Compose this group's skeletons and palettes with a compute shader.

        False where there is no context to do it in, no compute in the driver,
        or no palette to write into -- and then the caller does the same
        arithmetic in numpy instead.

        The CPU-side joint matrices are still refreshed every
        :attr:`BOUNDS_INTERVAL` frames, because they are what each mesh's
        bounds are worked out from and nothing reads them back off the GPU.
        """
        skeleton = self._compute_skeleton()
        if skeleton is None:
            return False
        targets = self._palette_targets(group)
        if targets is None:
            return False
        if not skeleton.run(pose, targets, self._palette.buffer):
            return False
        self._note_written()
        if self._bounds:
            self._skin_group(group, pose)
        return True

    def _blend_on_gpu(self, group: list[Member], read_joints: bool = True) -> bool:
        """Sample, blend, compose and skin this group entirely on the GPU.

        False -- and the caller does it all in numpy -- unless every figure of
        the group is doing what the blend shader reads: layers in order, each
        masked or not, and additive only where the device adds them. What the scenegraph reads of
        the result is worked out here afterwards, for those joints only.
        """
        skeleton = self._compute_skeleton()
        layout = self._layout
        if skeleton is None or layout is None:
            return False
        if not skeleton.clip_index and not skeleton.describe_clips(self._all_samplers(), layout.rest_pose()):
            return False
        played = self._blend_tables(group, skeleton)
        if played is None:
            return False
        tracks, layers, spans, masks = played
        targets = self._palette_targets(group)
        if targets is None:
            return False
        if not (skeleton.blend(tracks, layers, spans, masks)
                and skeleton.run(None, targets, self._palette.buffer,
                                 count=len(group))):
            return False
        self._note_written()
        if read_joints:
            self._write_read_joints(group)
        return True

    # -- the same work, from tables the caller keeps ----------------------
    def play_tables(self, members: Sequence[Member], mode: Any) -> Optional[PlayTables]:
        """What ``members`` play, as the tables the blend of ``mode``'s device reads; None where the crowd poses on the processor there or a
        member plays what the blend does not read (a clip the device was not given, an additive layer where the device adds none).

        Every layer that has tracks of a weight above zero has a row, whatever its own weight, so a caller that keeps the
        tables writes a layer's weight (a walker's walk) and a track's time into their rows and the rows stay where they are.
        """
        self._mode = mode
        skeleton = self._compute_skeleton()
        layout = self._layout
        if skeleton is None or layout is None:
            return None
        if not skeleton.clip_index and not skeleton.describe_clips(self._all_samplers(), layout.rest_pose()):
            return None
        clip_index = skeleton.clip_index
        tracks: list[tuple[float, float, float, float]] = []
        layers: list[tuple[float, float, float, float]] = []
        spans: list[tuple[int, int]] = []
        track_of: list[Any] = []
        layer_of: list[Any] = []
        masks = _MaskTable(layout, skeleton.mask_words(), self._mask_bits)
        for member in members:
            first = len(layers)
            for layer in member.mixer.layers:
                playing = [track for track in layer.tracks if track.weight > 0]
                if not playing:
                    continue
                additive = layer.additive
                if additive and not skeleton.blends_additive:
                    return None
                start = len(tracks)
                for track in playing:
                    clip = clip_index.get(track.clip.name)
                    if clip is None:
                        return None
                    tracks.append((clip, track.time, track.weight, track.reference if additive else 0.0))
                    track_of.append(track)
                layers.append((start, -len(playing) if additive else len(playing), masks.index(layer), layer.weight))
                layer_of.append(layer)
            spans.append((first, len(layers) - first))
        return PlayTables(np.asarray(tracks, dtype=np.float32).reshape(-1, 4), np.asarray(layers, dtype=np.float32).reshape(-1, 4),
                          np.asarray(spans, dtype=np.int32).reshape(-1, 2), masks.rows(), track_of, layer_of)

    def member_targets(self, members: Sequence[Member], mode: Any) -> Optional[np.ndarray]:
        """Where each skinned mesh of ``members`` reads its joints, as ``(K, 4)`` int64 rows of ``(member, skin, mesh slot, palette base)`` in the
        order of the members; None where the crowd poses on the processor on ``mode``'s device or a mesh has no range of its palette.

        A figure's levels share one range, which is one row.  The rows stand while the palette's ranges do (its ``stamp``) and each skin has
        the list of meshes it had.
        """
        self._mode = mode
        skeleton = self._compute_skeleton()
        if skeleton is None:
            return None
        plans = self.members[0].mixer._skin_plans
        skeleton.describe_skins([(slots, bind) for _s, slots, bind, _m in plans])
        joints = [self.skeleton_joints(index) for index in range(len(plans))]
        palette = self._palette
        rows: list[tuple[int, int, int, int]] = []
        for figure, member in enumerate(members):
            for index, (skin, _slots, _bind, mesh_slot) in enumerate(member.mixer._skin_plans):
                written = set()
                for mesh in skin.meshes:
                    base = mesh.skin_from_gpu(mode, joints[index], palette)
                    if base is None:
                        return None
                    if base not in written:
                        written.add(base)
                        rows.append((figure, index, mesh_slot, base))
        return np.asarray(rows, dtype=np.int64).reshape(-1, 4)

    def pose_tables(self, count: int, tables: PlayTables, targets: np.ndarray, mode: Any) -> bool:
        """Blend and skin ``count`` figures on ``mode``'s device from ``tables`` (:meth:`play_tables`, with ``spans`` the figures' own rows)
        and ``targets`` (:meth:`member_targets` rows, numbered by figure); False where the device does not, and the caller poses them with
        :meth:`update`.

        Nothing is read from the figures' mixers: the times and weights are the tables'.
        """
        self._mode = mode
        skeleton = self._compute_skeleton()
        if skeleton is None or not len(targets):
            return False
        plans = self.members[0].mixer._skin_plans
        skeleton.describe_skins([(slots, bind) for _s, slots, bind, _m in plans])
        if not (skeleton.blend(tables.tracks, tables.layers, tables.spans, tables.masks)
                and skeleton.run(None, targets, self._palette.buffer, count=count)):
            return False
        note = getattr(self._palette, 'note_written', None)
        if note is not None:
            note(targets[:, 3])
        self.groups = 1
        return True

    def tables_key(self, mode: Any) -> Any:
        """What the crowds whose figures one :class:`JoinedCrowds` can pose have in common on ``mode``'s device; None where this crowd
        poses on the processor there."""
        self._mode = mode
        skeleton = self._compute_skeleton()
        return None if skeleton is None else skeleton.join_key()

    @property
    def palette(self) -> Any:
        """The joint palette the crowd's compute passes write, once it has one."""
        return self._palette

    def _write_read_joints(self, group: list[Member]) -> None:
        """Put the joints something reads onto the scenegraph, and no others.

        The pose is on the GPU and nothing reads it back, but a weapon hanging
        off a hand is reached by walking the scenegraph -- so that hand, and
        the joints down to it, have to say where they are. That is a handful of
        joints out of a skeleton, and working out a handful is a fraction of
        working out all of them: the clips are read for those joints only.
        """
        layout = self._layout
        if layout is None:
            return
        wanted = [member.mixer.writable_slots() for member in group]
        if not sum(len(slots) for slots in wanted):
            return
        slots = np.unique(np.concatenate(wanted)).astype(np.int32)
        columns = np.full(layout.n, 0, dtype=np.intp)
        columns[slots] = np.arange(len(slots))
        self._write_slots(group, self._partial_pose(group, slots), wanted,
                          columns=columns)

    def _partial_pose(self, group: list[Member],
                      slots: np.ndarray) -> tuple[np.ndarray, ...]:
        """The pose of ``slots`` only, for every figure of a plain group."""
        layout = self._layout
        assert layout is not None
        count = len(group)
        positions = np.full(layout.n, -1, dtype=np.int32)
        positions[slots] = np.arange(len(slots), dtype=np.int32)
        restriction = _Restriction(slots, positions)
        pose = (np.repeat(layout.rest_translation[slots][None], count, axis=0),
                np.repeat(layout.rest_rotation[slots][None], count, axis=0),
                np.repeat(layout.rest_scale[slots][None], count, axis=0))
        first = group[0].mixer
        for index, layer in enumerate(first.layers):
            tracks = [track for track in layer.tracks if track.weight > 0]
            if not tracks or not layer.weight:
                continue
            # The same choice the whole-skeleton pose makes: one clip at full
            # weight is a scatter, not a blend.
            if self._plain(group, index, len(tracks)):
                self._lay_layer(group, index, pose, restriction=restriction)
            else:
                self._apply_layer(group, index, len(tracks), pose,
                                  restriction=restriction)
        return pose

    def _all_samplers(self) -> list[ClipSampler]:
        """Every clip of the build, regrouped, in a stable order."""
        first = self.members[0].mixer
        return [self._sampler(clip) for _name, clip in sorted(first.clips.items())]

    def _blend_tables(self, group: list[Member], skeleton: Any) -> Optional[tuple]:
        """What every figure is playing, as the tables the blend shader reads.

        ``(tracks, layers, spans, masks)`` -- or None where any figure is doing
        something the shader does not read, and the whole group is then blended
        in numpy instead.
        """
        clip_index = skeleton.clip_index
        tracks: list[tuple[float, float, float, float]] = []
        layers: list[tuple[float, float, float, float]] = []
        spans: list[tuple[int, int]] = []
        masks = _MaskTable(self._layout, skeleton.mask_words(), self._mask_bits)
        for member in group:
            first = len(layers)
            for layer in member.mixer.layers:
                if not layer.weight or not layer.tracks:
                    continue
                additive = layer.additive
                if additive and not skeleton.blends_additive:
                    return None
                start = len(tracks)
                for track in layer.tracks:
                    if track.weight <= 0:
                        continue
                    clip = clip_index.get(track.clip.name)
                    if clip is None:
                        return None
                    tracks.append((clip, track.time, track.weight, track.reference if additive else 0.0))
                count = len(tracks) - start
                if not count:
                    continue
                layers.append((start, -count if additive else count,
                               masks.index(layer), layer.weight))
            spans.append((first, len(layers) - first))
        return tracks, layers, spans, masks.rows()

    def _compute_skeleton(self) -> Any:
        """The compute-shader skeleton for this crowd's rig, built on first use."""
        mode = getattr(self, '_mode', None)
        layout = self._layout
        if mode is None or layout is None or not self.compute:
            return None
        if layout._any_baked:
            # The compute shader composes joints from translation, rotation and scale; a joint that is a matrix (sheared, mirrored) is posed on the processor.
            return None
        from OpenGLContext.character import gpuskeleton
        from OpenGLContext.scenegraph.skinning import ranges_for
        if self._skeleton is not None:
            # A context given a new device makes a new palette; the skeleton that wrote the old one goes with it.
            if ranges_for(mode) is self._palette:
                return self._skeleton
            self._skeleton.release()
            self._skeleton = None
        elif self._skeleton_tried:
            return None
        self._skeleton_tried = True
        found = gpuskeleton.skeleton_for(mode, layout.parent, layout.n)
        if found is None:
            return None
        self._skeleton, self._palette = found
        return self._skeleton

    def _palette_targets(self, group: list[Member]) -> Optional[list[tuple]]:
        """Where every skinned mesh of the group reads its joints.

        One entry per mesh, since a mesh is what holds a range of the palette;
        two meshes of one skin are two entries carrying the same joints.  The
        entries are kept while the group is the same figures, the palette is the
        same one with the ranges it gave out (its ``stamp``), and every skin's
        meshes are the ones they were, each with the range a compute pass fills.
        """
        skeleton = self._skeleton
        # Figures of one build have the same slots and inverse binds, and the crowd's first is the same object in every frame.
        plans = self.members[0].mixer._skin_plans
        skeleton.describe_skins([(slots, bind) for _s, slots, bind, _m in plans])
        palette = self._palette
        held = self._targets
        # A palette that counts the ranges it gives out and back (a WebGPU device's) says when the ranges found are still the ranges.
        stamp = getattr(palette, 'stamp', None)
        if (held is not None and stamp is not None and held.palette is palette and held.stamp == stamp and len(held.group) == len(group)
                and all(map(operator.is_, held.group, group))):
            # A skin given another mesh (a level of the figure made later) is a mesh to find the range of.
            now = [mesh for member in group for skin, _slots, _bind, _slot in member.mixer._skin_plans for mesh in skin.meshes]
            if len(now) == len(held.meshes) and all(map(operator.is_, now, held.meshes)) and all(map(_COMPUTED, now)):
                return held.targets
        joints = [self.skeleton_joints(index) for index in range(len(plans))]
        mode = self._mode
        targets: list[tuple] = []
        meshes: list[Any] = []
        for figure, member in enumerate(group):
            for index, (skin, _slots, _bind, mesh_slot) in enumerate(
                    member.mixer._skin_plans):
                written = set()
                for mesh in skin.meshes:
                    base = mesh.skin_from_gpu(mode, joints[index], palette)
                    if base is None:
                        return None
                    meshes.append(mesh)
                    # A figure's levels share one range between them; writing
                    # it once is writing it for both.
                    if base not in written:
                        written.add(base)
                        targets.append((figure, index, mesh_slot, base))
        self._targets = _Targets(list(group), palette, getattr(palette, 'stamp', None), meshes, targets,
                                 np.fromiter((target[3] for target in targets), dtype=np.intp, count=len(targets)))
        return targets

    def _note_written(self) -> None:
        """Tell a palette that counts its writes (a WebGPU device's, :meth:`~OpenGLContext.passes.device.jointpalette.SkinPalette.note_written`) which
        ranges the compute pass just run fills: those of the group :meth:`_palette_targets` last found."""
        note = getattr(self._palette, 'note_written', None)
        if note is not None and self._targets is not None:
            note(self._targets.bases)

    def skeleton_joints(self, skin: int) -> int:
        """How many joints one skin of this crowd's build carries."""
        return int(self._skeleton.skin_counts[skin])

    # -- what comes out of the pose ---------------------------------------
    def _skin_group(self, group: list[Member], pose: tuple[np.ndarray, ...]) -> None:
        """Build every figure's joint matrices from one composed skeleton."""
        layout = self._layout
        assert layout is not None
        worlds = self._world_matrices(len(group), pose)
        identity = np.eye(4)
        for plan_index, (_skin, slots, inverse_bind, mesh_slot) in enumerate(
                group[0].mixer._skin_plans):
            known = slots >= 0
            if known.all():
                joints = worlds[:, slots]
            else:
                joints = np.tile(identity, (len(group), len(slots), 1, 1))
                joints[:, known] = worlds[:, slots[known]]
            node_inverse = (np.linalg.inv(worlds[:, mesh_slot]) if mesh_slot >= 0
                            else np.tile(identity, (len(group), 1, 1)))
            # Flat stacks rather than a broadcast triple product: multiplying
            # ``(1, J, 4, 4)`` into ``(F, J, 4, 4)`` takes numpy's slow path,
            # and the mesh-node inverse is one matrix per figure, so the rows
            # of all its joints can go through it in a single block.
            count, joint_count = joints.shape[0], joints.shape[1]
            matrices = (np.broadcast_to(inverse_bind, joints.shape
                                        ).reshape(-1, 4, 4)
                        @ joints.reshape(-1, 4, 4))
            matrices = (matrices.reshape(count, joint_count * 4, 4)
                        @ node_inverse).reshape(count, joint_count, 4, 4)
            for row, member in enumerate(group):
                plans = member.mixer._skin_plans
                if plan_index >= len(plans):
                    continue
                for mesh in plans[plan_index][0].meshes:
                    mesh.set_skin_matrices(matrices[row])

    def _world_matrices(self, count: int,
                        pose: tuple[np.ndarray, ...]) -> np.ndarray:
        """``(F, N, 4, 4)`` world matrices, one generation of the skeleton at a time."""
        layout = self._layout
        assert layout is not None
        n = layout.n
        local = compose_local(pose[0].reshape(-1, 3), pose[1].reshape(-1, 4),
                              pose[2].reshape(-1, 3))
        if layout._any_baked:
            baked = np.flatnonzero(layout.baked)
            for figure in range(count):
                local[figure * n + baked] = layout.baked_matrices[baked]
        world = local.reshape(count, n, 4, 4)
        for first, past, parents in layout.level_ranges:
            world[:, first:past] = world[:, first:past] @ world[:, parents]
        return world

    def _write_group(self, group: list[Member],
                     pose: tuple[np.ndarray, ...]) -> None:
        """Put each figure's pose onto its own scenegraph nodes."""
        self._write_slots(group, pose, [member.mixer.writable_slots()
                                        for member in group])

    def _write_slots(self, group: list[Member], pose: tuple[np.ndarray, ...],
                     wanted: list[np.ndarray],
                     columns: Optional[np.ndarray] = None) -> None:
        """Write the named joints of every figure, converting once for all of them.

        ``wanted`` is each figure's joints as rig slots; ``columns`` maps a rig
        slot to its place in the pose arrays, for a pose worked out for a few
        joints rather than the whole skeleton. A conversion out of numpy per
        figure -- let alone per joint -- is most of what writing a pose back
        costs, so the group's whole set is converted in one go and the loop
        that follows does nothing but assign.
        """
        counts = [len(slots) for slots in wanted]
        if not sum(counts):
            return
        slots = np.concatenate(wanted)
        figures = np.repeat(np.arange(len(group)), counts)
        places = slots if columns is None else columns[slots]
        translations = pose[0][figures, places].tolist()
        rotations = quat_xyzw_to_vrml_rows(pose[1][figures, places]).tolist()
        scales = pose[2][figures, places].tolist()
        at = 0
        for row, member in enumerate(group):
            mixer = member.mixer
            for slot in wanted[row]:
                mixer._write_slot(int(slot), translations[at], rotations[at],
                                  scales[at])
                at += 1


class JoinedCrowds:
    """Figures posed from tables kept from frame to frame, any of them with one call (:meth:`pose`).

    :meth:`of` makes one from the figures of a crowd, or of several crowds whose :meth:`Crowd.tables_key` is the same: figures of other
    builds on one rig layout, which one set of dispatches poses.  The figures are numbered in the order they were given, crowd after crowd.
    The caller writes the times and weights of a frame into :attr:`tables` (``tracks[:, 1]`` and ``layers[:, 3]``), as with
    :meth:`Crowd.play_tables`, and nothing is read from the figures' mixers.
    """

    def __init__(self, parts: Sequence[tuple[Crowd, Sequence[Member]]], made: Sequence[PlayTables], player: Any) -> None:
        self.parts = [(crowd, list(members)) for crowd, members in parts]
        self.members = [member for _crowd, members in self.parts for member in members]
        #: Which of :attr:`parts` each figure is of.
        self._part = np.repeat(np.arange(len(self.parts)), [len(members) for _crowd, members in self.parts])
        self._player = player
        masks = player.masks
        #: The tables of all the figures; a layer's mask is its row of ``masks``.
        self.tables = PlayTables(player.tracks, player.layers, player.spans[:, :2], masks,
                                 [track for each in made for track in each.track_of], [layer for each in made for layer in each.layer_of])
        #: The figures whose joints something outside the rig reads.
        self.readers = np.array([len(member.mixer.writable_slots()) > 0 for member in self.members], dtype=bool)
        self.palette = self.parts[0][0].palette
        self._stamp = getattr(self.palette, 'stamp', None)
        self._skins = [skin for member in self.members for skin, _slots, _bind, _slot in member.mixer._skin_plans]
        self._meshes = list(map(_MESHES, self._skins))

    @classmethod
    def of(cls, parts: Sequence[tuple[Crowd, Sequence[Member]]], mode: Any) -> Optional['JoinedCrowds']:
        """The figures of ``parts``, each ``(crowd, its members)``, posed together on ``mode``'s device; None where a crowd has no tables
        there (:meth:`Crowd.play_tables`) or the device does not join them."""
        made: list[PlayTables] = []
        described: list[tuple[Any, PlayTables, np.ndarray]] = []
        for crowd, members in parts:
            tables = crowd.play_tables(members, mode)
            targets = None if tables is None else crowd.member_targets(members, mode)
            if tables is None or targets is None:
                return None
            made.append(tables)
            described.append((crowd._compute_skeleton(), tables, targets))
        player = described[0][0].player(described)
        return None if player is None else cls(parts, made, player)

    def current(self) -> bool:
        """Whether the palette's ranges and the skins' meshes are those the tables were made with."""
        stamp = self._stamp
        for crowd, _members in self.parts:
            palette = crowd.palette
            if palette is not self.palette or getattr(palette, 'stamp', None) != stamp:
                return False
        return all(map(operator.is_, map(_MESHES, self._skins), self._meshes))

    def pose(self, figures: np.ndarray) -> bool:
        """Blend and skin the figures numbered ``figures``; False where the device did not, and the caller poses them with
        :meth:`Crowd.update`."""
        bases = self._player.pose(figures, self.palette.buffer)
        if bases is None:
            return False
        note = getattr(self.palette, 'note_written', None)
        if note is not None:
            note(bases)
        return True

    def write_read_joints(self, figures: np.ndarray) -> None:
        """Put the joints something outside the rig reads of the figures numbered ``figures`` onto the scenegraph, from their mixers."""
        parts = self._part[figures]
        for number, (crowd, _members) in enumerate(self.parts):
            chosen = figures[parts == number]
            if len(chosen):
                crowd._write_read_joints([self.members[figure] for figure in chosen.tolist()])


# ======================================================================
# The arithmetic, with a figure axis on it
# ======================================================================

class _MaskTable:
    """The distinct joint masks a group's layers use, as bits.

    A layer masked to the arms moves those joints and leaves the rest as it
    found them, and the shader asks that a bit at a time. Two layers masked to
    the same joints are one row here, which is what a crowd of figures all
    firing from the shoulder comes to.
    """

    def __init__(self, layout: Any, words: int, known: Optional[dict[Any, np.ndarray]] = None) -> None:
        self._layout = layout
        self._words = words
        self._rows: list[np.ndarray] = []
        self._of: dict[Any, int] = {}
        #: The bits of each mask over ``layout`` worked out before, which the crowd keeps from frame to frame.
        self._known = {} if known is None else known

    def index(self, layer: Any) -> float:
        """Which row this layer's mask is, or -1 where it masks nothing."""
        if layer.mask is None:
            return -1.0
        found = self._of.get(layer.mask)
        if found is None:
            found = len(self._rows)
            self._of[layer.mask] = found
            key = (layer.mask, self._words)
            bits = self._known.get(key)
            if bits is None:
                bits = self._known[key] = _mask_bits(layer.slot_mask(self._layout), self._words)
            self._rows.append(bits)
        return float(found)

    def rows(self) -> Optional[np.ndarray]:
        return np.stack(self._rows) if self._rows else None


def _mask_bits(flags: np.ndarray, words: int) -> np.ndarray:
    """A boolean per joint as ``words`` of thirty-two bits."""
    out = np.zeros(words, dtype=np.uint32)
    for slot in np.flatnonzero(flags):
        out[slot >> 5] |= np.uint32(1) << np.uint32(slot & 31)
    return out


class _Restriction:
    """The few joints a partial pose is being worked out for.

    A figure whose pose lives on the GPU still owes the scenegraph the joints
    something reaches through -- a hand with a weapon on it, and the joints
    down to that hand. This is which ones, and the narrowed clips that answer
    for them; the views are kept, because which joints those are changes when
    equipment does and not per frame.
    """

    __slots__ = ('slots', 'positions')

    def __init__(self, slots: np.ndarray, positions: np.ndarray) -> None:
        self.slots = slots
        self.positions = positions

    def narrow(self, sampler: ClipSampler) -> ClipSampler:
        return sampler.restricted(self.slots, self.positions)


class _GroupBlend:
    """A layer's running weighted mean of one path, for every figure at once.

    The arithmetic of :class:`~OpenGLContext.character.mixer._Blend`, over
    ``(figures, slots)`` instead of ``(slots,)``.
    """

    __slots__ = ('values', 'total', 'touched', 'rotation')

    def __init__(self, count: int, n: int, width: int, rotation: bool) -> None:
        self.values = np.zeros((count, n, width), dtype='d')
        self.total = np.zeros((count, n), dtype='d')
        self.touched = np.zeros((count, n), dtype=bool)
        self.rotation = rotation

    def add(self, slots: np.ndarray, values: np.ndarray, weights: np.ndarray,
            rows: Optional[np.ndarray] = None) -> None:
        """Fold one track into the mean, for the figures ``rows`` names.

        ``rows`` is which figures of the group this call answers for -- the
        ones playing the clip that was just sampled -- or None for all of them.
        """
        if not len(slots):
            return
        if rows is None:
            index = (slice(None), slots)
        else:
            index = np.ix_(rows, slots)
        seen = self.touched[index]
        current = self.values[index]
        running = self.total[index]
        weight = weights[:, None]
        fraction = weight / (running + weight)
        if self.rotation:
            shape = current.shape
            blended = quat_slerp_rows(
                current.reshape(-1, shape[2]), values.reshape(-1, shape[2]),
                fraction.ravel()).reshape(shape)
        else:
            blended = current + (values - current) * fraction[:, :, None]
        self.values[index] = np.where(seen[:, :, None], blended, values)
        self.total[index] = running + weight
        self.touched[index] = True

    def combine(self, path: str, target: np.ndarray, layer_weight: np.ndarray,
                additive: bool) -> None:
        """Write this layer's contribution over the pose built so far."""
        if not self.touched.any():
            return
        strength = layer_weight[:, None] * (
            self.total if additive else np.minimum(1.0, self.total))
        blended = (_add_group(path, target, self.values, strength) if additive
                   else _lerp_group(path, target, self.values, strength))
        target[:] = np.where(self.touched[:, :, None], blended, target)


def _lerp_group(path: str, current: np.ndarray, value: np.ndarray,
                strength: np.ndarray) -> np.ndarray:
    full = strength >= 1.0
    if full.all():
        return value
    if path == 'rotation':
        shape = current.shape
        out = quat_slerp_rows(current.reshape(-1, shape[2]),
                              value.reshape(-1, shape[2]),
                              strength.ravel()).reshape(shape)
    else:
        out = current + (value - current) * strength[:, :, None]
    return np.where(full[:, :, None], value, out)


def _delta_group(path: str, value: np.ndarray,
                 reference: np.ndarray) -> np.ndarray:
    if path == 'rotation':
        shape = value.shape
        return quat_multiply_rows(
            value.reshape(-1, shape[2]),
            quat_conjugate_rows(reference.reshape(-1, shape[2]))).reshape(shape)
    if path == 'scale':
        safe = np.where(np.abs(reference) < 1e-9, 1.0, reference)
        return np.asarray(value / safe)
    return np.asarray(value - reference)


def _add_group(path: str, current: np.ndarray, delta: np.ndarray,
               strength: np.ndarray) -> np.ndarray:
    if path == 'rotation':
        shape = delta.shape
        identity = np.zeros(shape)
        identity[..., 3] = 1.0
        eased = quat_slerp_rows(identity.reshape(-1, shape[2]),
                                delta.reshape(-1, shape[2]),
                                strength.ravel())
        return quat_multiply_rows(
            eased, current.reshape(-1, shape[2])).reshape(shape)
    if path == 'scale':
        return np.asarray(current * (1.0 + (delta - 1.0) * strength[:, :, None]))
    return np.asarray(current + delta * strength[:, :, None])
