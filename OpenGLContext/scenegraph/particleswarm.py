"""Emitters of one kind drawn as one: a :class:`Swarm` is the particles of every emitter that makes and moves them alike.

A level with a hundred flames has a hundred emitters with a handful of looks between them. Stepped and drawn each by
itself they cost a hundred pool steps, a hundred uploads and a hundred draws a frame, though the particles of one look move
by the same rules and are drawn with the same program, texture and blend. A swarm holds the particles of all of them in
one pool, which each emitter feeds from where it stands (:meth:`Swarm.advance`), and which is stepped, uploaded and
drawn once.

Which emitters share is :meth:`~OpenGLContext.scenegraph.particles.ParticleEmitter.swarmKey`: the fields that decide how a
particle moves, ages and looks. Where particles keep a scale (``particles.POOL_SCALES``), emitters of one look at different
sizes are one swarm: the swarm is of the look at a scale of 1, and each particle is born at its emitter's scale, which its size
and its gravity are multiplied by. Where an emitter is, which way it throws, its ``rate`` and its ``maxParticles`` stay its
own. An emitter that emits in its own space, from a ``source`` node, under ``physics`` nodes or by a colour ramp keeps its
own pool and its own draw.

:class:`Swarms` is what a render pass keeps: each frame it takes the swarmable emitters out of the blended draws it is
handed and puts a swarm in place of each group (:meth:`Swarms.gather`). A look gets a swarm once :data:`SWARM_MINIMUM`
emitters of it are drawn in one frame, and keeps it until :data:`SWARM_IDLE` frames pass without it; a scene with fewer is drawn emitter by emitter. A pass
that draws what it has gathered can name a lower number for additive looks, whose particles add the same in any order
(:data:`ADDITIVE_SWARM_MINIMUM` is the one the GL pass gives).

The particles in the air belong to the swarm, so they go on moving while the emitter that made them is out of view, and an
emitter's ``burst_at`` particles join the swarm at its next draw. A swarm is drawn once, at the mean depth of the emitters it
was gathered from, so blended looks (not additive ones) are ordered against other blended surfaces by that depth and not by
each emitter's own.
"""

from __future__ import annotations

import itertools
import math
import operator
from collections.abc import Callable, Hashable, Iterable
from typing import Any, Optional

import numpy as np

from OpenGLContext.events import systemtime
from OpenGLContext.scenegraph import particles
from OpenGLContext.scenegraph.particles import ParticleEmitter, ParticlePool
from OpenGLContext.scenegraph.particlesim import MAX_STEP, StepClock

__all__ = ['ADDITIVE_SWARM_MINIMUM', 'SWARM_IDLE', 'SWARM_MINIMUM', 'Swarm', 'Swarms', 'swarms_of']

#: How many emitters of one look a frame draws before they are drawn as a swarm.
SWARM_MINIMUM = 4

#: How many emitters of an additive look the GL pass draws before they are a swarm: their particles add the same in any order.
ADDITIVE_SWARM_MINIMUM = 2

#: How many calls of :meth:`Swarms.form` pass without a swarm before it is dropped. A pass calls it once for each view
#: it gathers, so ten seconds of one view at 60 frames a second.
SWARM_IDLE = 600


def _length(vector: np.ndarray) -> float:
    """The length of a short vector."""
    return math.sqrt(float(vector @ vector))


class _Roster:
    """What a swarm's members make each step, as arrays, for as long as the members are as they were."""

    def __init__(self, members: list[tuple[ParticleEmitter, Any]], carried: dict[ParticleEmitter, float], stamp: Any = None) -> None:
        self.emitters = [emitter for emitter, _path in members]
        #: The emitters and paths in turn, which a list of members is compared with in one pass.
        self._flat = list(itertools.chain.from_iterable(members))
        self.matrices = [path.transformMatrix() for _emitter, path in members]
        self.changes = [emitter._sets for emitter in self.emitters]
        poses = [emitter.swarmPose(path) for emitter, path in members]
        self.origins = np.array([origin for origin, _direction in poses], dtype=np.float64).reshape(-1, 3)
        self.velocities = np.array(
            [(direction if direction is not None else np.asarray(emitter.direction, dtype=np.float64)[:3]) * float(emitter.speed)
             for (emitter, _path), (_origin, direction) in zip(members, poses)], dtype=np.float64).reshape(-1, 3)
        self.low = self.origins.min(axis=0) if len(self.origins) else np.zeros(3)
        self.high = self.origins.max(axis=0) if len(self.origins) else np.zeros(3)
        self.rates = np.array([float(emitter.rate) for emitter in self.emitters], dtype=np.float64)
        #: Each member's scale (:meth:`~OpenGLContext.scenegraph.particles.ParticleEmitter.swarmScale`), which its particles are born at.
        self.scales = np.array([emitter.swarmScale() for emitter in self.emitters], dtype=np.float64)
        self.owed = np.array([carried.get(emitter, 0.0) for emitter in self.emitters], dtype=np.float64)
        self._stamp = stamp
        if stamp is not None:
            stamp.forget()
            for emitter, path in members:
                stamp.watch((emitter,))
                stamp.watch_path(path)
        self._counted = self._count()

    def _count(self) -> tuple[int, int]:
        """The signals the members and their paths have sent, and the restarts, bursts and fires of any emitter, which send none."""
        return (-1 if self._stamp is None else self._stamp.count, ParticleEmitter.touched)

    def holds(self, members: list[tuple[ParticleEmitter, Any]]) -> bool:
        """Whether ``members`` are these emitters, unchanged, at the places they were.

        Where the swarm was given the changes of its pass, the emitters' counts and the paths' matrices are not read while nothing the
        members and their paths send was counted.
        """
        if len(members) != len(self.emitters) or not all(map(operator.is_, itertools.chain.from_iterable(members), self._flat)):
            return False
        if self._stamp is not None and self._count() == self._counted:
            return True
        held = ([emitter._sets for emitter in self.emitters] == self.changes
                and all(map(operator.is_, (path.transformMatrix() for _emitter, path in members), self.matrices)))
        if held:
            self._counted = self._count()
        return held


class Swarm(ParticleEmitter):
    """The particles of the emitters sharing one :meth:`~OpenGLContext.scenegraph.particles.ParticleEmitter.swarmKey`.

    A swarm is a node of its own, drawn in the place of its members, so a pass draws it as it draws any emitter.
    """

    def __init__(self, key: tuple[Any, ...], like: ParticleEmitter, capacity: int, changes: Any = None) -> None:
        super().__init__(rate=0.0, burstOnStart=False, maxParticles=max(int(capacity), 1), **like.swarmFields())
        self.key = key
        self._stamp = None if changes is None else changes.stamp()
        self._members: list[tuple[ParticleEmitter, Any]] = []
        self._stepping = StepClock(longest=MAX_STEP)
        self._roster: Optional[_Roster] = None

    def swarmKey(self) -> Optional[tuple[Any, ...]]:
        """None: a swarm is not a member of another."""
        return None

    def dispose(self) -> None:
        """Let go of the members and their paths, and release the GL objects"""
        self._members = []
        self._roster = None
        if self._stamp is not None:
            self._stamp.forget()
        super().dispose()

    def gather(self, members: list[tuple[ParticleEmitter, Any]]) -> None:
        """Name the emitters, with the paths they are drawn at, that feed the next draw."""
        self._members = members
        wanted = sum(max(int(emitter.maxParticles), 1) for emitter, _path in members)
        if wanted > self.pool.capacity:
            self._pool = self.pool.resized(wanted)
            self.maxParticles = wanted

    def _rostered(self) -> _Roster:
        """The arrays of the members' emission, made again where a member or its place is not what they were made from."""
        roster = self._roster
        if roster is not None and roster.holds(self._members):
            return roster
        carried = {} if roster is None else dict(zip(roster.emitters, roster.owed.tolist()))
        for emitter, path in self._members:
            origin, direction = emitter.swarmPose(path)
            emitter._run_prewarm(origin, direction)
            if emitter._pool is not None and emitter._pool.live:
                self._adopt(emitter, emitter._pool)
            emission = emitter._emission
            carried[emitter] = carried.get(emitter, 0.0) + emission._owed
            emission._owed = 0.0
        self._roster = roster = _Roster(self._members, carried, self._stamp)
        self._fit_volume()
        return roster

    def _adopt(self, emitter: ParticleEmitter, own: ParticlePool) -> None:
        """Take the particles ``emitter`` has made on its own, in ``own``, into the swarm's pool, at the member's scale where particles keep one."""
        pool = self.pool
        before = pool.live
        pool.adopt(own)
        scale = emitter.swarmScale()
        if scale != 1.0 and pool.live > before:
            pool.scale[before:pool.live] = scale
            pool.size[before:pool.live] *= scale

    def _biggest(self) -> float:
        """The scale of the largest member, which the reach of the swarm is that many times the reach at a scale of 1."""
        roster = self._roster
        return float(roster.scales.max()) if roster is not None and len(roster.scales) else 1.0

    def _reach(self) -> float:
        """How far from where it starts a particle of the largest member gets, its own size included."""
        return super()._reach() * self._biggest()

    def advance(self, now: float) -> None:
        """Take what each member is due to emit, and step the pool by the time since the last step."""
        pool = self.pool
        step = self._stepping.step(now)
        roster = self._rostered()
        if len(roster.emitters):
            roster.owed += roster.rates * step
            counts = roster.owed.astype(np.int64)
            roster.owed -= counts
            if counts.any():
                pool.emit_many(
                    counts, roster.origins, roster.velocities, spread=self.spread,
                    speed_variation=self.speedVariation, lifetime=self.lifetime, lifetime_variation=self.lifetimeVariation,
                    size=1.0, size_variation=self.sizeVariation, spin=self.spin, spin_variation=self.spinVariation,
                    turned=not self.upright, **({'scale': roster.scales} if particles.POOL_SCALES else {}))
        pool.step(step, gravity=self.gravity, drag=self.drag)
        self._fit_volume()

    def _advance(self, origin: Any, direction: Any, frame: Any = None) -> None:
        """Step the swarm, for a pass that has a node step itself before it draws it: where each member stands is its own."""
        self.advance(systemtime.systemTime())

    def worldSphere(self, matrix: Any) -> tuple[np.ndarray, float]:
        """A sphere holding where every member emits from, their reach and the particles in the air: ``(centre, radius)``."""
        if self._members:
            roster = self._roster or self._rostered()
            low, high = roster.low, roster.high
        else:
            low = high = np.asarray(matrix, dtype=np.float64)[3, :3]
        centre = (low + high) * 0.5
        radius = _length(high - low) * 0.5 + self._reach()
        extent = self.pool.extent()
        if extent is not None:
            half = _length(extent[1] - extent[0]) * 0.5 + max(float(self.size), float(self.endSize)) * self._biggest()
            radius = max(radius, _length((extent[0] + extent[1]) * 0.5 - centre) + half)
        return centre, radius

    def nearestSphere(self, view: np.ndarray) -> tuple[np.ndarray, float]:
        """The sphere of the member nearest the camera and its reach, ``(centre, radius)``: how large the swarm is where it is largest on screen.

        ``view`` is the camera's model-view, in row vectors.
        """
        roster = self._roster or self._rostered()
        if not len(roster.origins):
            return self.worldSphere(view)
        eye = roster.origins @ view[:3, :3] + view[3, :3]
        return roster.origins[int(np.argmin(np.einsum('ij,ij->i', eye, eye)))], self._reach()

    def RenderTransparent(self, mode: Any = None) -> int:
        """Step the swarm and draw every particle of it in one call."""
        if getattr(mode, 'shadow_pass', False) or not getattr(mode, 'visible', True):
            return 1
        self.advance(systemtime.systemTime())
        if self.pool.live and self.ensure_gl():
            self._draw(mode)
        return 1


class Swarms:
    """The swarms of one render pass, by look."""

    def __init__(self, minimum: int = SWARM_MINIMUM, additive_minimum: Optional[int] = None, changes: Any = None,
                 release: Optional[Callable[[Swarm], None]] = None) -> None:
        self.minimum = int(minimum)
        #: What the swarms are given to count the signals of their members with (``passes.device.changewatch.Changes``), None where a pass has none.
        self._changes = changes
        #: How many emitters of an additive look are drawn before they are a swarm: ``minimum`` where it is not given.
        self.additive_minimum = self.minimum if additive_minimum is None else min(int(additive_minimum), self.minimum)
        self._swarms: dict[tuple[Any, ...], Swarm] = {}
        #: Called with a swarm that is dropped, for a pass to let go of what it made to draw it.
        self._release = release
        #: The calls of :meth:`form` so far, and the last of them each swarm was in.
        self._calls = 0
        self._formed: dict[tuple[Any, ...], int] = {}

    def __len__(self) -> int:
        return len(self._swarms)

    def form(self, members: list[tuple[ParticleEmitter, Any]],
             scope: Optional[Callable[[Any], Hashable]] = None) -> list[tuple[Swarm, list[int]]]:
        """The swarms ``members`` (emitters with the paths they are drawn at) make: each with the indices of the members in it.

        A swarm is made for a look once the minimum of its members are drawn together, and answers for it until
        :data:`SWARM_IDLE` calls pass without one of them.
        ``scope`` names, for a path, what else the draw of an emitter there depends on (the clip planes reaching it): emitters
        of one look in different scopes are in swarms of their own.
        """
        groups: dict[tuple[Any, ...], list[int]] = {}
        for index, (emitter, path) in enumerate(members):
            key = emitter.swarmKey()
            if key is not None:
                groups.setdefault(key if scope is None else (key, scope(path)), []).append(index)
        formed = []
        for key, found in groups.items():
            swarm = self._swarms.get(key)
            if swarm is None:
                if len(found) < (self.additive_minimum if members[found[0]][0].blending == 'additive' else self.minimum):
                    continue
                swarm = self._swarms[key] = Swarm(key, members[found[0]][0], sum(int(members[i][0].maxParticles) for i in found), self._changes)
            swarm.gather([members[i] for i in found])
            self._formed[key] = self._calls
            formed.append((swarm, found))
        self._drop_idle()
        self._calls += 1
        return formed

    def again(self, swarms: Iterable[Swarm]) -> None:
        """Count a call of :meth:`form` whose answer is known to be ``swarms``, those of an earlier call."""
        for swarm in swarms:
            self._formed[swarm.key] = self._calls
        self._drop_idle()
        self._calls += 1

    def _drop_idle(self) -> None:
        """Drop the swarms no member has been drawn for in :data:`SWARM_IDLE` calls"""
        for key in [key for key, last in self._formed.items() if self._calls - last >= SWARM_IDLE]:
            del self._formed[key]
            swarm = self._swarms.pop(key)
            if self._release is not None:
                self._release(swarm)
            swarm.dispose()

    def gather(self, records: list[tuple[int, tuple[Any, ...]]],
               scope: Optional[Callable[[Any], Hashable]] = None) -> list[tuple[int, tuple[Any, ...]]]:
        """``records`` (the pass's ``(index, (key, modelview, matrix, volume, path, node))`` pairs of blended draws) with the
        emitters of each swarm replaced by one record of the swarm, at the mean of their depths.

        ``scope`` is :meth:`form`'s."""
        pairs = [pair for pair in records if hasattr(pair[1][5], 'swarmKey')]
        if len(pairs) < self.additive_minimum and not self._swarms:
            return records
        formed = self.form([(pair[1][5], pair[1][4]) for pair in pairs], scope)
        if not formed:
            return records
        taken = {id(pairs[i]) for _swarm, found in formed for i in found}
        kept = [pair for pair in records if id(pair) not in taken]
        kept.extend(self._record(swarm, [pairs[i] for i in found]) for swarm, found in formed)
        return kept

    def gather_nodes(self, entries: list[tuple[Any, Any, Any]],
                     scope: Optional[Callable[[Any], Hashable]] = None) -> list[tuple[Any, Any, Any]]:
        """``entries`` (a pass's ``(shape, path, node)`` of layer nodes) with the emitters of each swarm replaced by one entry of the swarm.

        ``scope`` is :meth:`form`'s."""
        found = [(index, entry) for index, entry in enumerate(entries) if hasattr(entry[2], 'swarmKey')]
        if len(found) < self.additive_minimum and not self._swarms:
            return entries
        formed = self.form([(entry[2], entry[1]) for _index, entry in found], scope)
        if not formed:
            return entries
        taken = {found[i][0] for _swarm, group in formed for i in group}
        kept = [entry for index, entry in enumerate(entries) if index not in taken]
        kept.extend((swarm, found[group[0]][1][1], swarm) for swarm, group in formed)
        return kept

    @staticmethod
    def _record(swarm: Swarm, found: list[tuple[int, tuple[Any, ...]]]) -> tuple[int, tuple[Any, ...]]:
        """The draw of ``swarm``: the record of the member at the middle depth, placed at the mean depth of them all."""
        depths = [float(pair[1][1][3][2]) for pair in found]
        mean = sum(depths) / len(depths)
        nearest = min(found, key=lambda pair: abs(float(pair[1][1][3][2]) - mean))
        index, (sort, modelview, matrix, volume, path, _node) = nearest
        placed = np.array(modelview, dtype=np.float64)
        placed[3][2] = mean
        return index, (sort, placed, matrix, volume, path, swarm)


def swarms_of(holder: Any, additive_minimum: Optional[int] = None, changes: Any = None,
              release: Optional[Callable[[Swarm], None]] = None) -> Swarms:
    """The :class:`Swarms` kept on ``holder``, a render pass, made on first use with the arguments given (:class:`Swarms`)."""
    held = getattr(holder, '_swarms', None)
    if held is None:
        held = holder._swarms = Swarms(additive_minimum=additive_minimum, changes=changes, release=release)
    return held
