"""Physics: the service a context hosts for its rigid bodies.

One :class:`Physics` holds a world, steps it, and keeps it in step with the
scenegraph. The application adds bodies and reads and changes them through
:class:`~OpenGLContext.physics.body.Body` handles; it writes no tick code::

    body = physics.add_dynamic(ball, translation=(0, 4.5, -2), mass=2.0)
    body.apply_impulse((0, 0, 3))

The world is stepped by an engine (:mod:`OpenGLContext.physics.engine`): Jolt,
on pyjoltphysics' world thread, free-running or in lockstep with the frame.
Changes travel to it as plain-data commands; results come back once a frame in
:meth:`Physics.frame`, which writes poses onto the nodes, delivers events to
their handlers and applies the scene changes handlers queued from the stepping
thread. A ``Physics`` holds no GL and needs no
context, so a tool or a test builds one and steps it by hand with :meth:`step`.
"""
from __future__ import annotations

import collections
import concurrent.futures
import dataclasses
import itertools
import logging
import math
import os
import queue
import threading
import time
import weakref
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from OpenGLContext.events.handoff import Updates
from OpenGLContext.physics.body import Body
from OpenGLContext.physics.character import Character
from OpenGLContext.physics.engine import Engine, EngineUnavailable, make_engine
from OpenGLContext.physics.checks import number, vector
from OpenGLContext.physics.callbacks import is_physics_callback
from OpenGLContext.physics.colliders import SceneryTracker
from OpenGLContext.physics.events import Collision
from OpenGLContext.physics.filters import Approach, Filters
from OpenGLContext.physics.handlers import NAME_OF, STEP_EVENTS, Handler, HandlerTable
from OpenGLContext.physics.joints import READINGS, Joint, make_joint
from OpenGLContext.physics.materials import Materials
from OpenGLContext.physics.poses import quat_to_vrml_rotation, vrml_rotation_to_quat, vrml_rotations_to_quats, write_poses
from OpenGLContext.physics.proxy import DEFAULT_DENSITY, Proxy
from OpenGLContext.physics.ragdolls import (
    Ragdoll, RagdollMode, RagdollSpec, forward_kinematics, pose_rows,
)
from OpenGLContext.physics.records import (
    BodyBatch, BodySpec, Command, Motion, PhysicsEvent, Snapshot, Step,
)
from OpenGLContext.physics.sources import SourceHandle
from OpenGLContext.physics.settings import PhysicsDefinition
from OpenGLContext.physics.softbodies import SoftBody, SoftBodyFrame, SoftBodySpec
from OpenGLContext.physics.softmesh import SoftMesh
from OpenGLContext.physics.stepview import StepHook, StepView
from OpenGLContext.physics.vehicles import Vehicle, VehicleSettings
from OpenGLContext.physics.types import (
    CharacterCapabilities, EngineInfo, GravityZone, Hit, Material, Poses, WorldCounts,
)

__all__ = ['Physics']

log = logging.getLogger(__name__)

#: How many removed bodies are still named by events about their last contacts.
RETIRED_KEPT = 4096
_ZERO3 = np.zeros(3)
#: The closing speed, in metres a second, a strike must exceed to make the sound of its material.
SOUND_SPEED = 1.0
#: The closing speed that plays a material's sound at full gain.
SOUND_FULL = 6.0
#: The ``feature`` of a ground drawn on cells, as a fraction of a cell: the world samples the
#: ground at half the feature, a fifth of a cell.
DRAWN_GROUND_GRID = 0.4


@dataclass(frozen=True, slots=True)
class _State:
    """A body's pose and velocity as one read found it."""
    position: np.ndarray
    axis_angle: np.ndarray
    velocity: np.ndarray
    angular_velocity: np.ndarray
    asleep: bool


class Physics:
    """The rigid-body world of one context, and the handles to what is in it."""

    def __init__(self, definition: PhysicsDefinition | None = None, *,
                 wake: Callable[[], Any] | None = None,
                 mark: Callable[..., Any] | None = None,
                 recording: Callable[[], bool] | None = None,
                 audio: Callable[[], Any] | None = None,
                 mount: Callable[[Any, bool], Any] | None = None,
                 render_thread: int | None = None,
                 scene: Callable[[], Any] | None = None) -> None:
        definition = definition if definition is not None else PhysicsDefinition()
        definition.validate()
        self.definition = definition
        self._wake = wake
        #: ``mark(name, **fields)`` writes to the session journal, when ``recording()`` says one is kept.
        self._mark = mark
        self._recording = recording
        #: Gives the context's audio, asked only when a material's sound is to be played.
        self._audio = audio
        #: ``mount(node, True)`` puts a node in the scene drawn now, once, moving it from a scene
        #: no longer drawn; ``mount(node, False)`` takes it out.
        self._mount = mount
        #: ``scene()`` gives the scene whose shapes are scenery; the first frame looks at it.
        self._scene = scene
        #: Whether the world waits for the scenery ``scene()`` held at the first frame
        #: before its first step (:meth:`_scenery_joined`).
        self._awaiting_scenery = scene is not None
        self._overlay: Any = None
        self._zones_placed: tuple[Any, ...] = ()
        self.materials = Materials(self)
        #: The collision filters sent to the world (``collision_filter=`` of the ``add_*`` calls).
        self.filters = Filters(lambda index, given: self._send_world('filter', index, given))
        #: Scene changes the stepping thread queues for the render thread (``render.set`` and ``render.call``).
        self.render = Updates(wake=wake, owner=render_thread)
        self.handlers = HandlerTable()
        self._uids = itertools.count(1)
        self._seq = itertools.count(1)
        self._bodies: dict[int, Body] = {}
        self._by_node: dict[Any, Body] = {}
        self._movers: list[Body] = []
        self._retired: collections.OrderedDict[int, Body] = collections.OrderedDict()
        self._snapshot: Snapshot | None = None
        #: The body at each row of the snapshot row table ``_posed_rows``, the version
        #: whose poses the nodes hold, and rows held back for a pending place.
        self._pose_rows: list[Body | None] = []
        self._posed_rows: dict[int, int] | None = None
        self._posed_layout = -1
        self._posed_version: int | None = None
        self._held: list[int] = []
        self._awake = False
        self._enabled = bool(definition.enabled)
        self._gravity = tuple(float(v) for v in definition.gravity)
        self._closed = False
        #: Whether the world is held inline whatever the definition's mode (:meth:`pin_inline`).
        self._pinned = False
        #: The last failure logged for each source and character (:meth:`_guarded`).
        self._failures: weakref.WeakKeyDictionary[Any, tuple[type, str]] = weakref.WeakKeyDictionary()
        #: The engine's error :meth:`frame` has raised, so it is raised once.
        self._raised: BaseException | None = None
        #: The first exception code the service calls raised since the last frame, kept for
        #: :meth:`frame` to raise where the definition's ``handlerErrors`` is ``raise``.
        self._handler_error: BaseException | None = None
        #: Removed bodies whose handlers end once the world has applied the removal
        #: and their last events are delivered: (command sequence, id).
        self._gone: list[tuple[int, int]] = []
        #: The engine that steps the world (:mod:`OpenGLContext.physics.engine`).
        self._engine: Engine = make_engine(definition, wake=wake)
        self._install_hooks()
        self.scenery = SceneryTracker(self)
        #: The spec of each body in the world, for the proxy overlay.
        self._specs: dict[int, BodySpec] = {}
        self._characters: list[Character] = []
        #: The bodies that characters walk through, by id.
        self._passable: set[int] = set()
        self._sources: list[SourceHandle] = []
        self._cooker: concurrent.futures.ThreadPoolExecutor | None = None
        self._cooked_results: queue.SimpleQueue[tuple[Body, BodySpec | None]] = queue.SimpleQueue()
        self._outstanding = 0
        #: How many scenery shapes have been cooked.
        self.cooked = 0
        #: The functions :meth:`on_step` registered, called after each step.
        self._step_hooks: list[StepHook] = []
        self._zone_ids = itertools.count(1)
        #: The vehicles by id, changed on either thread under ``_vehicles_lock``.
        self._vehicles: dict[int, Vehicle] = {}
        self._vehicles_lock = threading.Lock()
        self._vehicle_ids = itertools.count(1)
        self._ragdoll_ids = itertools.count(1)
        #: The ragdoll each bone belongs to, by the bone's uid.
        self._ragdoll_of: dict[int, Ragdoll] = {}
        #: The uids of bodies rays, sweeps and overlaps pass through (:attr:`Body.queryable`).
        self._unqueried: set[int] = set()
        #: Render-thread seconds spent posing ragdolls and uploading soft bodies, and the
        #: frames they were spent over, since :meth:`deformable_costs` last read them.
        self._render_costs: dict[str, float] = {'ragdolls': 0.0, 'soft bodies': 0.0}
        self._cost_frames = 0
        #: The meshes soft bodies move, written each frame (:meth:`add_soft_mesh`).
        self._soft_meshes: list[SoftMesh] = []

    # -- the engine -----------------------------------------------------
    def _install_hooks(self) -> None:
        engine = self._engine
        engine.on_events.append(self._on_worker_events)
        engine.before_step.append(self._run_step_handlers('before-step'))
        engine.after_step.append(self._run_step_handlers('after-step'))
        engine.wants_steps.append(self.handlers.has_step_handlers)
        engine.material_of = lambda name: self.materials.get(name).material
        engine.body_of = self._body_of
        engine.framed_characters = lambda: [one for one in self._characters if one.framed]
        engine.guard = self._guarded
        engine.wants_events = self.handlers.has_physics_handlers
        engine.refused = self._refused
        engine.hook_failed = self._handler_failed
        engine.after_step.append(self._run_step_hooks)
        engine.wants_steps.append(self._step_hooks_want_steps)

    def _refused(self, command: Command) -> None:
        """Mark the body or ragdoll a refused command was to make dead, and let go of it on the
        render thread."""
        later = self._engine.on_engine_thread()
        if command.op == 'ragdoll':
            ragdoll = self._ragdoll_of.get(command.args[1][0])
            if ragdoll is not None and ragdoll.alive:
                ragdoll.alive = False
                for bone in ragdoll.bones:
                    bone.alive = False
                if later:
                    self.render.call(self._forget_ragdoll, ragdoll, 0)
                else:
                    self._forget_ragdoll(ragdoll, 0)
            return
        if command.op not in ('add', 'soft_body'):
            return
        body = self._bodies.get(command.uid)
        if body is None or not body.alive:
            return
        body.alive = False
        self._send_record(Command('remove', body.uid, (), 0))
        if later:
            self.render.call(self._forget, body, 0)
        else:
            self._forget(body, 0)

    def _handler_failed(self, error: BaseException) -> None:
        """Keep ``error``, logged already, for the next frame to raise where the definition asks."""
        if self.definition.handlerErrors == 'raise' and self._handler_error is None:
            self._handler_error = error

    def _raise_handler_error(self) -> None:
        error, self._handler_error = self._handler_error, None
        if error is not None:
            raise error

    def _check_room(self, count: int) -> None:
        """Raise ValueError where ``count`` more bodies would take the world past ``maxBodies``.

        A removal makes room once the world has applied it, at its next step.
        """
        most = int(self.definition.maxBodies)
        held = self._engine.held_bodies()
        if held + count > most:
            raise ValueError('%d more bodies would take the world past maxBodies (%d; it holds %d)'
                             % (count, most, held))

    def _ensure_started(self) -> None:
        if self._enabled and not self._closed and not self._awaiting_scenery:
            self._engine.start()

    def _scenery_joined(self) -> bool:
        """Whether the scenery of the scene is in the world, so the world may take its first step.

        The first call looks at ``scene()``, before the render pass has drawn
        it, and starts the cooking of its shapes. Until every one has joined,
        the world takes no step, so a body added on top of scenery is not
        moved through the place the scenery is about to be, however long the
        frames are. An inline world waits here for the cooking, so its first
        step is the same on every run however fast the cooking thread is; a
        threaded world draws frames while it waits.
        """
        if self.scenery.generation is None and self._scene is not None:
            root = self._scene()
            if root is not None:
                self.scenery.update(root, object())
        if self._mode() == 'inline' and self._outstanding:
            self._wait_for_scenery()
        self._pump_cooked()
        if self._outstanding:
            return False
        self._awaiting_scenery = False
        return True

    @property
    def closed(self) -> bool:
        """Whether :meth:`close` has been called."""
        return self._closed

    @property
    def engine(self) -> EngineInfo:
        """The engine that steps the world: its name, version, step rate and precision."""
        return self._engine.info()

    @property
    def counts(self) -> WorldCounts:
        """How many bodies the world holds and how many pairs touch, as its last published step left them.

        Both are 0 before the world has published a step.
        """
        return self._engine.counts(self._snapshot)

    # -- configuration --------------------------------------------------
    def set_config(self, definition: PhysicsDefinition) -> None:
        """Apply ``definition`` between ticks: gravity, the longest catch-up, damping and the mode.

        Bodies stay as they are. A world held inline by :meth:`pin_inline` keeps
        stepping inline and takes the new mode when it is let go. Raises
        ValueError, changing nothing, for a definition the service cannot run,
        and for one with another ``engine`` or ``tickHz``: both are chosen when
        the service is made.
        """
        definition.validate()
        if definition.engine != self.definition.engine:
            raise ValueError('the engine is chosen when the service is made; this one runs %s'
                             % (self.definition.engine,))
        self._check_step(float(definition.tickHz), 'tickHz')
        self.definition = definition
        self._send_world('config', float(definition.tickHz), float(definition.maxCatchUp))
        self.gravity = tuple(definition.gravity)
        self._enabled = bool(definition.enabled)
        if self._mode() != self._worker_mode():
            self._switch(self._mode())
        elif not self._enabled:
            self._engine.stop()
        elif self._movers:
            self._ensure_started()

    def pin_inline(self, on: bool = True) -> None:
        """Hold the world inline whatever the definition's mode, or let it go back to that mode.

        A recorded session and a capture hold it inline, so the world is a
        function of the clock and of the commands. Commands waiting for a
        thread's world are carried over, in order. A world held inline waits
        for its scenery's cooking before each step: scenery the render pass
        finds while drawing one frame is in the world for the next frame's step.
        """
        self._pinned = bool(on)
        self._engine.pin(self._pinned)
        if self._mode() != self._worker_mode():
            self._switch(self._mode())

    def _mode(self) -> str:
        """The mode the world steps in: inline while pinned, else the definition's."""
        return 'inline' if self._pinned else self.definition.mode

    def _worker_mode(self) -> str:
        return self._engine.mode

    def _switch(self, mode: str) -> None:
        """Step the world in ``mode`` from now on, carrying the waiting commands over in order.

        Raises RuntimeError, leaving the engine as it is, where its thread is
        still in a step once the engine's stop has waited for it.
        """
        self._engine.set_mode(mode)
        if self._movers:
            self._ensure_started()

    def enable(self, on: bool = True, tick_frequency: float | None = None) -> None:
        """Run the world, or pause it with every body where it is.

        A paused world takes no steps. Bodies added or removed, writes and
        joints made while it is paused are kept in order and reach the world
        when it runs again. ``tick_frequency``, in steps a second, must be the
        rate the world steps at: the step is chosen when the service is made
        (``PhysicsDefinition.tickHz``), and another raises ValueError, changing
        nothing.
        """
        if tick_frequency is not None:
            self._check_step(number(tick_frequency, 'tick_frequency', positive=True),
                             'tick_frequency')
        self._enabled = bool(on)
        if not self._enabled:
            self._engine.stop()
        elif self._movers:
            self._ensure_started()

    def _check_step(self, tick_hz: float, name: str) -> None:
        """Raise ValueError where ``tick_hz`` is not the rate the world steps at."""
        made = 1.0 / self._engine.step_dt
        if abs(tick_hz - made) > 1e-9 * made:
            raise ValueError('%s is %g, and this world steps %g steps a second: the step is '
                             'chosen when the service is made (PhysicsDefinition.tickHz)'
                             % (name, tick_hz, made))

    @property
    def gravity(self) -> tuple[float, ...]:
        """Gravity as an acceleration in metres a second squared."""
        return self._gravity

    @gravity.setter
    def gravity(self, value: Iterable[float]) -> None:
        self._gravity = vector(value, 'gravity')
        self._send_world('gravity', self._gravity)

    @property
    def time(self) -> float:
        """The world's clock: the seconds of fixed steps it has taken, as last published.

        Inside a step's handlers it is the live clock, the time that step began,
        which is the ``time`` of the :class:`~OpenGLContext.physics.records.Step`
        they are given. A world that is not busy is not stepped, so its clock
        stands while nothing moves.
        """
        if self._engine.on_engine_thread():
            return self._engine.live_time()
        snapshot = self._snapshot
        return 0.0 if snapshot is None else float(snapshot.time)

    # -- adding bodies --------------------------------------------------
    def add_static(self, node: Any, proxy: Any = None, **options: Any) -> Body:
        """Make ``node`` a body that never moves and stops what meets it.

        A node has one body at a time: adding a second raises ValueError until
        the first is removed. ``node`` is None for a body that is only a shape, such as a level cooked
        elsewhere: ``physics.add_static(None, proxy=Proxy.trimesh(points, indices))``.
        The other ``add_*`` calls take None the same way, and ``translation=`` and
        ``rotation=`` place the body.
        """
        return self._add('static', node, proxy, options)

    def add_dynamic(self, node: Any, proxy: Any = None, **options: Any) -> Body:
        """Make ``node`` a body the world moves: it falls, collides and answers pushes.

        Options: ``mass`` in kilograms (default from the shape's volume and
        ``density``), ``density``, ``translation`` and ``rotation`` to place the
        node first, ``material`` (a preset or defined name or a
        :class:`~OpenGLContext.physics.types.Material`), ``friction``, ``restitution``,
        ``linear_damping``, ``angular_damping``, ``gravity_factor`` (1 by default;
        see :meth:`Body.set_gravity_factor`) and ``collision_filter``.
        """
        return self._add('dynamic', node, proxy, options)

    def add_kinematic(self, node: Any, proxy: Any = None, **options: Any) -> Body:
        """Make ``node`` a body moved by code that pushes dynamic bodies and is never pushed."""
        return self._add('kinematic', node, proxy, options)

    def add_trigger(self, node: Any, proxy: Any = None, **options: Any) -> Body:
        """Make ``node`` a volume that reports what enters and leaves it and stops nothing."""
        return self._add('trigger', node, proxy, options)

    _OPTIONS = frozenset({'mass', 'density', 'translation', 'rotation', 'material', 'friction',
                          'restitution', 'linear_damping', 'angular_damping', 'collision_filter',
                          'blocks_characters', 'gravity_factor'})

    def _add(self, kind: str, node: Any, proxy: Any, options: dict[str, Any], *,
             motion: Motion | None = None,
             pose: tuple[tuple[float, ...], tuple[float, ...]] | None = None,
             derived: bool = False) -> Body:
        """Make a body of ``kind`` for ``node``.

        ``motion`` replaces the motion the options describe, ``pose`` is a world
        position and quaternion in place of the node's own, and ``derived`` marks
        a body the service made from the scene rather than one the application added.
        """
        unknown = set(options) - self._OPTIONS
        if unknown:
            raise TypeError('unknown option %s for add_%s' % (', '.join(sorted(unknown)), kind))
        options = _checked(options)
        self._check_room(1)
        if node is None:
            if not isinstance(proxy, Proxy):
                raise TypeError('a body with no node needs a shape: proxy=Proxy.box(...), '
                                'Proxy.trimesh(...) or another Proxy constructor')
            shape = proxy
            at, turned = options.get('translation'), options.get('rotation')
            position = np.asarray(_ZERO3 if at is None else at, dtype='d')[:3]
            axis_angle = np.asarray((0.0, 0.0, 1.0, 0.0) if turned is None else turned,
                                    dtype='d')[:4]
        else:
            held = self._by_node.get(node)
            if held is not None and held.alive and not held.derived:
                raise ValueError('%r already has a body, %r: remove it first' % (node, held))
            if options.get('translation') is not None:
                node.translation = tuple(options['translation'])
            if options.get('rotation') is not None:
                node.rotation = tuple(options['rotation'])
            self._claim(node)
            shape = self._proxy(node, proxy, kind)
            position = np.asarray(node.translation, dtype='d')[:3]
            axis_angle = np.asarray(node.rotation, dtype='d')[:4]
        quaternion = tuple(vrml_rotation_to_quat(axis_angle))
        if pose is not None:
            position = np.asarray(pose[0], dtype='d')
            quaternion = pose[1]
            axis_angle = quat_to_vrml_rotation(quaternion)
        dynamic = kind == 'dynamic'
        linear = options.get('linear_damping')
        angular = options.get('angular_damping')
        factor = options.get('gravity_factor')
        factor = 1.0 if factor is None else factor
        if motion is None:
            mass = 0.0
            if dynamic:
                mass = options['mass'] if options.get('mass') is not None else shape.mass(
                    options.get('density') or DEFAULT_DENSITY)
            motion = Motion(
                mass if dynamic else 1.0,
                float(self.definition.linearDamping if linear is None else linear),
                float(self.definition.angularDamping if angular is None else angular), factor)
        mass = float(motion.mass) if dynamic else 0.0
        uid = next(self._uids)
        material = self._material(options)
        named = options.get('material') if isinstance(options.get('material'), str) else None
        sounding = self.materials.sound_of(named) is not None
        spec = BodySpec(uid, kind, shape, motion, tuple(position), quaternion, material,
                        self.filters.index(options.get('collision_filter')), report=sounding)
        body = Body(self, uid, kind, node, shape, position, axis_angle, mass,
                    motion.linear_damping, motion.angular_damping, motion.gravity_factor)
        body.derived = derived
        body.material = named
        body._surface = self._coefficients(material)
        if sounding:
            self._send_world('logging', True)
        self._bodies[uid] = body
        if node is not None:
            self._by_node[node] = body
        if kind in ('dynamic', 'kinematic'):
            self._movers.append(body)
        if not self._closed:
            self._send(Command('add', uid, (spec,), next(self._seq)))
            if kind in ('dynamic', 'kinematic'):
                self._ensure_started()
            if not options.get('blocks_characters', True):
                self._passable.add(uid)
                self._let_characters_through(uid)
        return body

    def _let_characters_through(self, *uids: int) -> None:
        """Have the controllers of the characters walk through the bodies ``uids``."""
        for character in self._characters:
            character._controller.ignore.update(uids)

    @property
    def passable(self) -> tuple[Body, ...]:
        """The bodies characters walk through (``blocks_characters=False``), in the order added."""
        return tuple(self._bodies[uid] for uid in sorted(self._passable) if uid in self._bodies)

    def passable_slots(self) -> list[int]:
        """The uids of the bodies characters walk through."""
        return sorted(self._passable)

    def _claim(self, node: Any) -> None:
        """Remove the scenery bodies made for ``node`` and for the shapes under it."""
        stack = [node]
        while stack:
            current = stack.pop()
            body = self._by_node.get(current)
            if body is not None and body.derived:
                self.remove(body)
            stack.extend(getattr(current, 'children', None) or ())

    def _material(self, options: dict[str, Any]) -> Any:
        given = options.get('material')
        if isinstance(given, str):
            self.materials.get(given)
        friction, restitution = options.get('friction'), options.get('restitution')
        if friction is None and restitution is None:
            return given
        known = self.materials._known.get(given) if isinstance(given, str) else None
        base = known.material if known is not None else (
            Material() if given is None else Material.coerce(given))
        return Material(
            staticFriction=base.staticFriction if friction is None else float(friction),
            dynamicFriction=base.dynamicFriction if friction is None else float(friction),
            restitution=base.restitution if restitution is None else float(restitution),
            frictionCombine=base.frictionCombine, restitutionCombine=base.restitutionCombine)

    def _coefficients(self, material: Any) -> Material:
        """The coefficients of ``material``: a defined or preset name, a Material, or None for the default."""
        if isinstance(material, str):
            return self.materials.get(material).material
        return Material.coerce(material)

    def _proxy(self, node: Any, proxy: Any, kind: str) -> Proxy:
        dynamic = kind in ('dynamic', 'kinematic')
        if isinstance(proxy, Proxy):
            return proxy
        if proxy is None:
            return Proxy.from_node(node, 'auto', dynamic)
        if isinstance(proxy, str):
            return Proxy.from_node(node, proxy, dynamic)
        return Proxy.from_node(proxy, 'auto', dynamic)

    def scenery_changed(self, root: Any, generation: Any) -> int:
        """Make static bodies of the shapes ``root`` holds that no body claims.

        The render pass calls this each frame with the scene and a number that
        changes when the scene's paths do; nothing is looked at while the number
        is the same. Returns how many shapes were new. The shapes' triangles are
        cooked off this thread and each body joins the world when its cooking is done.
        """
        return self.scenery.update(root, generation)

    def _derive(self, node: Any) -> Body:
        """A static body for scenery ``node``, waiting for its triangles to be cooked."""
        uid = next(self._uids)
        body = Body(self, uid, 'static', node, None, _ZERO3, (0.0, 0.0, 1.0, 0.0), 0.0)
        body.derived = True
        self._bodies[uid] = body
        self._by_node[node] = body
        return body

    def _cook_later(self, body: Body, make_spec: Callable[[], BodySpec | None]) -> None:
        """Run ``make_spec`` on the cooking thread; :meth:`frame` adds the body when it is done."""
        body._pending = True
        if self._cooker is None:
            self._cooker = concurrent.futures.ThreadPoolExecutor(
                max_workers=1, thread_name_prefix='physics-cook')
        self._outstanding += 1

        def job() -> None:
            try:
                spec = make_spec()
            except Exception:
                log.exception('could not cook the collider of %r', body.node)
                spec = None
            self._cooked_results.put((body, spec))

        self._cooker.submit(job)

    @property
    def cooking(self) -> int:
        """How many scenery colliders are still being cooked."""
        return self._outstanding

    def wait_cooked(self, timeout: float = 10.0) -> bool:
        """Wait until the cooking in progress is done and its bodies are in the world.

        Returns False if it is not done in ``timeout`` seconds.
        """
        deadline = time.monotonic() + timeout
        while True:
            self._pump_cooked()
            if self._outstanding == 0:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.002)

    #: The seconds a world held inline waits for its scenery's cooking before a step.
    COOK_WAIT = 60.0

    def _wait_for_scenery(self) -> None:
        """Wait for the scenery being cooked, so it joins a world held inline before the next step.

        The step a collider first takes part in is then the same on every run,
        however fast the cooking thread is.
        """
        if not self.wait_cooked(self.COOK_WAIT):
            log.warning('scenery still cooking after %.0f s; the world steps without it',
                        self.COOK_WAIT)

    def _pump_cooked(self) -> None:
        while True:
            try:
                body, spec = self._cooked_results.get_nowait()
            except queue.Empty:
                return
            self._outstanding -= 1
            self.cooked += 1
            body._pending = False
            deferred, body._deferred = body._deferred, []
            if not body.alive:
                continue
            if spec is None:
                self.remove(body)
                continue
            body.proxy = spec.proxy
            if not self._closed:
                self._send(Command('add', body.uid, (spec,), next(self._seq)))
                for op, args in deferred:
                    seq = next(self._seq)
                    self._send(Command(op, body.uid, args, seq))
                    if op == 'place' and body._placed is not None:
                        body._placed = (seq, *body._placed[1:])

    def add_ground(self, ground: Any, extent: Any = None, height_range: Any = None,
                   feature: float | None = None, **options: Any) -> Body:
        """Make a static body of land that answers a height at each ``(x, z)``.

        ``ground`` is any object with ``sample(x, z)``, as a
        :class:`~OpenGLContext.scenegraph.vegetation.grid.Ground` has, so the
        surface a body meets is the one the terrain node draws. A ground that also
        has ``normal(x, z)``, an ``(..., 3)`` array of unit normals, is asked for
        its normals where the height's slope would cost several samples. ``extent`` is
        ``((x_min, z_min), (x_max, z_max))`` or None for land without an edge;
        ``height_range`` is ``(lowest, highest)`` and is found by sampling a
        grid of the extent (or 1000 metres about the origin) when it is not given.
        ``feature`` is the horizontal distance over which the land changes
        appreciably, and the world holds the ground sampled on a grid of half of
        it. Left out it is a metre; for a height field, which is drawn as
        triangles on cells, it is two fifths of a cell, so that the world's
        surface lies within a few millimetres of the drawn one. A grid of another
        size splits the cells along other diagonals, and a body rests up to a
        centimetre above or below what the player sees. Options are the material
        options of :meth:`add_static`.
        """
        if feature is None:
            from OpenGLContext.physics.landscape import ground_figures  # noqa: PLC0415 only a ground added by hand needs it
            drawn = getattr(ground, 'grid', None) is not None or getattr(ground, 'spacing', None) is not None
            feature = DRAWN_GROUND_GRID * ground_figures(ground, extent)[2] if drawn else 1.0
        low, high = height_range if height_range is not None else _sampled_heights(ground, extent)
        proxy = Proxy.heightfield(sample=ground.sample, normal=getattr(ground, 'normal', None),
                                  vectorized=True, extent=extent,
                                  height_range=(float(low), float(high)), feature=float(feature))
        return self._add_object('static', ground, proxy, options)

    def _add_object(self, kind: str, key: Any, proxy: Proxy, options: dict[str, Any]) -> Body:
        """A body for something that is not a scenegraph node, found by ``key``."""
        unknown = set(options) - self._OPTIONS
        if unknown:
            raise TypeError('unknown option %s' % ', '.join(sorted(unknown)))
        named = options.get('material')
        body = self._add_placed(kind, proxy, (0.0, 0.0, 0.0), None, self._material(options),
                                self.filters.index(options.get('collision_filter')),
                                named if isinstance(named, str) else None)
        self._by_node[key] = body
        return body

    def _add_placed(self, kind: str, proxy: Proxy, position: Any, orientation: Any = None,
                    material: Any = None, collision_filter: int = -1,
                    named: str | None = None) -> Body:
        """A static body with no node, standing at ``position`` turned by the quaternion ``orientation``.

        ``named`` is the name of its material, which says what a strike on it sounds like.
        """
        self._check_room(1)
        uid = next(self._uids)
        quaternion = (0.0, 0.0, 0.0, 1.0) if orientation is None else tuple(
            float(v) for v in orientation)
        place = tuple(float(v) for v in position)
        sounding = self.materials.sound_of(named) is not None
        spec = BodySpec(uid, kind, proxy, Motion(), place, quaternion,
                        material, collision_filter, report=sounding)
        body = Body(self, uid, kind, None, proxy, np.asarray(place), quat_to_vrml_rotation(quaternion),
                    0.0)
        body.material = named
        body._surface = self._coefficients(material)
        if sounding:
            self._send_world('logging', True)
        self._bodies[uid] = body
        if not self._closed:
            self._send(Command('add', uid, (spec,), next(self._seq)))
        return body

    def add_collider_source(self, source: Any, focus: Callable[[], Any] | None = None,
                            **options: Any) -> SourceHandle:
        """Have ``source`` make colliders as ``focus`` nears them and drop them as it leaves.

        ``source.update(focus)`` returns a
        :class:`~OpenGLContext.physics.sources.Changes`; it is called once a
        frame with the position of the focus, which is what the callable
        ``focus`` returns (the first character's feet where it is left out).

        ``options`` are those of :meth:`add_static_instances`: ``material``,
        ``friction``, ``restitution`` and ``collision_filter``. Every body the
        source makes is given them.
        """
        if focus is None:
            if not self._characters:
                raise ValueError('a collider source needs a focus: pass focus=, or add a character first')
            watched = self._characters[0]

            def focus() -> Any:
                return watched.position

        named = options.get('material')
        handle = SourceHandle(self, source, focus, self._material(options),
                              self.filters.index(options.get('collision_filter')),
                              named if isinstance(named, str) else None)
        self._sources.append(handle)
        return handle

    def add_static_instances(self, proxy: Proxy, positions: Any, **options: Any) -> StaticInstances:
        """Make a static body at each row of ``positions`` (an ``(n, 3)`` array), all of one shape.

        For trunks, posts and rocks: the world holds the shape once and the
        bodies in bulk. The bodies have no handles; the returned set removes
        them together.
        """
        points = np.asarray(positions, dtype='d')
        if points.ndim != 2 or points.shape[1] != 3 or len(points) == 0:
            raise ValueError('positions are an (n, 3) array with at least one row, not shape %r'
                             % (points.shape,))
        self._check_room(len(points))
        first = next(self._uids)
        for _ in range(len(points) - 1):
            next(self._uids)
        batch = BodyBatch(first, proxy, points, self._material(options),
                          self.filters.index(options.get('collision_filter')))
        if not self._closed:
            self._send(Command('add_many', 0, (batch,), next(self._seq)))
        return StaticInstances(self, first, len(points))

    def add_gravity_zone(self, region: Any, gravity: Any = 9.81, toward: Any = None,
                         priority: int = 0, replace: bool = False, stop: bool = False) -> GravityZone:
        """Change gravity inside ``region``, a :class:`~OpenGLContext.physics.zones.Box` or ``Sphere``.

        ``gravity`` is an acceleration vector in metres a second squared, or a
        magnitude pointing down, or toward ``toward``, a point, where that is
        given. A higher ``priority`` wins; ``replace`` drops the lower ones
        instead of adding to them, and ``stop`` ends the counting at this zone.
        """
        values = np.atleast_1d(np.asarray(gravity, dtype='d'))
        strength, direction = float(values[0]), (0.0, -1.0, 0.0)
        if toward is None and values.size == 3:
            strength = float(np.linalg.norm(values))
            if strength > 0.0:
                direction = (float(values[0] / strength), float(values[1] / strength),
                             float(values[2] / strength))
        point = None if toward is None else vector(toward, 'toward')
        zone = GravityZone(region, strength, direction, point, int(priority),
                           bool(replace), bool(stop), uid=next(self._zone_ids))
        self._send_world('gravity_zone', zone)
        return zone

    def zones_changed(self, placed: Any) -> bool:
        """Bring the world's zone gravity to the scene's zones, as the render pass places them.

        Returns whether they were other placements than last time.
        """
        from OpenGLContext.physics.zones import ZoneRegion, gravity_zones  # noqa: PLC0415 imports the scenegraph
        from OpenGLContext.scenegraph.zone import GRAVITY  # noqa: PLC0415 imports the scenegraph

        carrying = tuple(zone for zone in placed if zone.setting(GRAVITY) is not None)
        if len(carrying) == len(self._zones_placed) and all(
                one is other for one, other in zip(carrying, self._zones_placed, strict=True)):
            return False
        self._zones_placed = carrying
        self._send_world('gravity_zones', ZoneRegion, gravity_zones(carrying))
        return True

    def show_proxies(self, on: bool = True) -> None:
        """Draw the box and sphere bodies as wireframes where they are, to see what the world
        collides with; False takes the drawing out."""
        if on and self._overlay is None and self._mount is not None:
            from OpenGLContext.physics.debugdraw import ProxyOverlay  # noqa: PLC0415 imports the scenegraph

            self._overlay = ProxyOverlay(self)
            self._overlay.update()
            self._mount(self._overlay.root, True)
        elif not on and self._overlay is not None:
            if self._mount is not None:
                self._mount(self._overlay.root, False)
            self._overlay = None

    def add_character(self, node: Any = None, capabilities: Any = None,
                      position: Any = (0.0, 0.0, 0.0), gravity: float | None = None, *,
                      model: Any = None, animations: Any = None, parent: Any = None,
                      fit: bool = True, facing: bool = True,
                      pass_group: str | None = None, ragdoll: Any = None) -> Character:
        """Make a walker standing with its feet at ``position``.

        ``capabilities`` is a :class:`~OpenGLContext.physics.types.CharacterCapabilities`
        (speeds, jump height, capsule size, mass). The character is stepped in
        :meth:`frame`.

        ``node``, where given, is placed at the feet each frame. ``model`` is a
        :class:`~OpenGLContext.character.model.CharacterModel`, a loaded glTF scene, the
        bytes of a ``.glb``, or a path or URL; the character wears it in a node
        it makes, appended to ``parent`` where that is given, scaled to the
        capsule's height unless ``fit`` is false, and turned toward where the
        character goes unless ``facing`` is false. The model's shapes are not
        scenery: the world collides with the capsule alone. ``animations`` is a
        :class:`~OpenGLContext.character.locomotion.ClipMap`, ``'ual'`` for the
        Universal Animation Library's names or ``'guess'`` to match the model's
        clip names to the roles; the model then plays them for what the
        character is doing. Characters given the same ``pass_group`` name walk
        through one another (:attr:`Character.pass_group`).

        ``ragdoll`` lets a character wearing a humanoid model fall as a
        ragdoll (:class:`~OpenGLContext.character.ragdoll.CharacterRagdoll`,
        :attr:`Character.ragdoll`): True builds its bones from the model as
        fitted, a :class:`~OpenGLContext.character.ragdoll.RagdollRig` built
        before is used as it is.
        """
        caps = CharacterCapabilities.coerce(capabilities)
        pull = float(np.linalg.norm(self._gravity)) if gravity is None else float(gravity)
        wearing = _model_of(model)
        clip_map = _clip_map_of(animations, wearing)
        turn = None
        if wearing is not None:
            from OpenGLContext.scenegraph.transform import Transform  # noqa: PLC0415 imports the scenegraph

            if fit:
                self._fit_model(wearing, caps)
            _not_scenery(wearing.group)
            turn = Transform(children=[wearing.group])
            if node is None:
                node = Transform(translation=tuple(float(v) for v in position), children=[turn])
            else:
                node.children = [*node.children, turn]
            if parent is not None:
                parent.children.append(node)
        from OpenGLContext.character.facing import Facing  # noqa: PLC0415 only a character with a body needs it

        made = Character(self, node, caps, position, pull, model=wearing, clip_map=clip_map,
                         facing=Facing() if facing and wearing is not None else None,
                         turn_node=turn)
        self._characters.append(made)
        made.pass_group = pass_group
        if ragdoll is not None and ragdoll is not False:
            from OpenGLContext.character.ragdoll import CharacterRagdoll  # noqa: PLC0415 only a character that falls needs it

            CharacterRagdoll(made, None if ragdoll is True else ragdoll)
        return made

    @staticmethod
    def _fit_model(model: Any, capabilities: Any) -> None:
        """Scale ``model`` to the capsule's standing height, its lowest point at the feet."""
        from OpenGLContext.character.facing import fit_to_height, model_bounds  # noqa: PLC0415 only a character with a body needs it

        bounds = model_bounds(model)
        if bounds is not None:
            fit_to_height(bounds[0], bounds[1], float(capabilities.standHeight)).place(model.group)

    @property
    def characters(self) -> tuple[Character, ...]:
        """The characters in the world, in the order they were added."""
        return tuple(self._characters)

    def _register_body(self, kind: str, proxy: Proxy, centre: Any) -> Body:
        """A body of ``kind`` with no node the engine made itself, such as a character's capsule."""
        uid = next(self._uids)
        body = Body(self, uid, kind, None, proxy, np.asarray(centre, dtype='d'),
                    (0.0, 0.0, 1.0, 0.0), 0.0)
        self._bodies[uid] = body
        return body

    def log_handler_failure(self, function: Callable[..., Any], argument: Any) -> None:
        """Log that a handler raised, once for each function."""
        log.exception('physics handler %r failed on %r', function, argument)

    def cook(self, node: Any, strategy: str = 'auto', dynamic: bool = True) -> Proxy:
        """A :class:`Proxy` cooked from what ``node`` draws, to share between bodies."""
        return Proxy.from_node(node, strategy, dynamic)

    def set_contact_filter(self, function: Callable[[Approach], Any] | None) -> None:
        """Ask ``function(approach)`` about each pair as it first touches; None asks nothing.

        ``approach`` is an :class:`~OpenGLContext.physics.filters.Approach`: the
        two bodies, how fast and how hard they meet, where and along what
        normal. True or None solves the pair; False lets the two pass through
        each other until they part, as a pane that breaks under the blow lets
        the ball through. Only pairs with a body that has a handler are asked.
        It runs on the thread that steps the world, so it reads bodies and
        does not change the scene.
        """
        if not self._closed:
            self._engine.set_contact_filter(function)

    # -- joints (OpenGLContext.physics.joints) ----------------------------
    def add_hinge(self, body: Any, to: Any = None, *, anchor: Any, axis: Any,
                  limits: Any = None, motor: Any = None, collide: bool = False) -> Joint:
        """Hold ``body`` to ``to`` (a body or node; None for the world) so it turns about ``axis`` through ``anchor``.

        ``anchor`` and ``axis`` are world coordinates as the bodies stand now.
        ``limits`` is ``(lower, upper)`` in radians from the angle it starts at;
        ``motor`` is ``(speed, torque)`` in radians a second and newton-metres.
        """
        return make_joint(self, 'hinge', body, to, anchor=anchor, axis=axis, limits=limits,
                          motor=motor, collide=collide)

    def add_ball(self, body: Any, to: Any = None, *, anchor: Any,
                 collide: bool = False) -> Joint:
        """Hold ``body`` to ``to`` at the world point ``anchor``, about which both turn freely."""
        return make_joint(self, 'ball', body, to, anchor=anchor, collide=collide)

    def add_slider(self, body: Any, to: Any = None, *, axis: Any, limits: Any = None,
                   motor: Any = None, collide: bool = False) -> Joint:
        """Let ``body`` slide against ``to`` along ``axis`` only, neither turning against the other.

        ``limits`` is ``(lower, upper)`` in metres from where it starts;
        ``motor`` is ``(speed, force)`` in metres a second and newtons.
        """
        return make_joint(self, 'slider', body, to, axis=axis, limits=limits, motor=motor,
                          collide=collide)

    def add_distance(self, body: Any, to: Any = None, *, anchor: Any = None,
                     to_anchor: Any = None, length: float | None = None,
                     collide: bool = False) -> Joint:
        """Keep the world point ``anchor`` on ``body`` at ``length`` metres from ``to_anchor`` on ``to``.

        The anchors default to the bodies' centres; the world needs its
        ``to_anchor``. ``length`` defaults to the distance between them now.
        """
        return make_joint(self, 'distance', body, to, anchor=anchor, to_anchor=to_anchor,
                          length=length, collide=collide)

    def add_universal(self, body: Any, to: Any = None, *, anchor: Any, axis: Any, to_axis: Any,
                      collide: bool = False) -> Joint:
        """Hold ``body`` to ``to`` at ``anchor`` so a spin about ``axis`` on ``body`` turns ``to_axis`` on ``to``.

        A universal (cardan) joint: ``axis`` turns with ``body`` and
        ``to_axis`` with ``to`` (the world where ``to`` is None), and the two
        keep the angle between them they start at. Each body turns freely
        about its own axis. The axes are world directions as the bodies stand
        now and must not lie along one line.
        """
        return make_joint(self, 'universal', body, to, anchor=anchor, axis=axis, to_axis=to_axis,
                          collide=collide)

    def add_wheel(self, body: Any, to: Any = None, *, anchor: Any, steering_axis: Any, axle: Any,
                  steering_limits: Any = None, motor: Any = None, steering_motor: Any = None,
                  suspension: Any = None, collide: bool = False) -> Joint:
        """Hold wheel ``body`` to ``to`` so it spins about ``axle`` and steers about ``steering_axis``.

        ``steering_axis`` is carried by ``to`` and ``axle`` by the wheel; both
        are world directions as the bodies stand now. ``steering_limits`` is
        ``(lower, upper)`` in radians; equal limits lock the steering.
        ``motor`` is ``(speed, torque)`` for the axle and ``steering_motor``
        for the steering, in radians a second and newton-metres.
        ``suspension`` is ``(stiffness, damping)`` in newtons a metre and
        newton-seconds a metre, a spring along the steering axis; without it
        the anchor is held. :attr:`Joint.angles` reads the steering and the spin.
        """
        return make_joint(self, 'wheel', body, to, anchor=anchor, axis=steering_axis,
                          to_axis=axle, limits=steering_limits, motor=motor,
                          steering_motor=steering_motor, suspension=suspension, collide=collide)

    def add_motor(self, body: Any, to: Any = None, *, axes: Any, torques: Any,
                  collide: bool = True) -> Joint:
        """Turn ``body`` against ``to`` about up to three ``axes`` with ``torques``, every step.

        ``axes`` are world directions as the bodies stand now, carried by ``to``
        (the world where ``to`` is None); ``torques`` are newton-metres, one for
        each axis, turning ``body`` forward and ``to`` back. The joint holds
        nothing else, so the two collide unless ``collide`` is false.
        :meth:`Joint.drive` with ``torques=`` changes them.
        """
        return make_joint(self, 'motor', body, to, axes=axes, torques=torques, collide=collide)

    # -- vehicles ---------------------------------------------------------
    def add_vehicle(self, chassis: Body, settings: VehicleSettings) -> Vehicle:
        """Put the dynamic body ``chassis`` on wheels; returns its :class:`~OpenGLContext.physics.vehicles.Vehicle`.

        ``settings`` is a :class:`~OpenGLContext.physics.vehicles.VehicleSettings`
        in the chassis's own frame. The engine casts the wheels and drives
        the tyres every tick; :meth:`Vehicle.set_input
        <OpenGLContext.physics.vehicles.Vehicle.set_input>` drives it.
        Removing the chassis removes the vehicle. An engine without vehicles
        raises NotImplementedError.
        """
        if not isinstance(settings, VehicleSettings):
            raise TypeError('settings must be VehicleSettings, not %r' % (type(settings).__name__,))
        if not isinstance(chassis, Body) or chassis.kind != 'dynamic' or not chassis.alive:
            raise ValueError("a vehicle's chassis is a dynamic body in the world, not %r" % (chassis,))
        if chassis._pending:
            raise ValueError('the chassis %r is waiting for its shape to be cooked' % (chassis,))
        vid = next(self._vehicle_ids)
        self._engine.add_vehicle(vid, chassis.uid, settings)
        made = Vehicle(self, vid, chassis, settings)
        with self._vehicles_lock:
            self._vehicles[vid] = made
        return made

    @property
    def vehicles(self) -> tuple[Vehicle, ...]:
        """The vehicles in the world, in the order they were added."""
        with self._vehicles_lock:
            return tuple(self._vehicles.values())

    def _remove_vehicle(self, vehicle: Vehicle) -> None:
        """Take ``vehicle`` out of the world; :meth:`Vehicle.remove` calls this."""
        with self._vehicles_lock:
            held = self._vehicles.pop(vehicle.uid, None)
        if held is not None and not self._closed:
            self._engine.remove_vehicle(vehicle.uid)

    # -- ragdolls and soft bodies -----------------------------------------
    def _require(self, feature: str) -> None:
        if not getattr(self._engine, feature):
            raise EngineUnavailable('%s need the jolt engine; the %s engine has none'
                                    % (feature.replace('_', ' '), self._engine.name))

    def add_ragdoll(self, spec: RagdollSpec, position: Any = (0.0, 0.0, 0.0),
                    rotation: Any = (0.0, 0.0, 0.0, 1.0), mode: RagdollMode | str = 'limp',
                    collision_filter: Any = None, pose: Any = None,
                    queryable: bool = True, *, velocity: Any = None,
                    angular_velocity: Any = None, blocks_characters: bool = True) -> Ragdoll:
        """Put a ragdoll in the world, standing in its rest pose or ``pose``, and return its handle.

        ``position`` and ``rotation`` (a quaternion ``(x, y, z, w)``) place the
        ragdoll's frame, which the root bone's translation is in. ``mode`` is
        a :class:`~OpenGLContext.physics.ragdolls.RagdollMode` or its name.
        ``collision_filter`` is a filter's name or definition, as the ``add_*``
        calls take one. ``pose`` is ``(rotations, translations)`` as
        :meth:`Ragdoll.set_pose` takes them: the bones start there at rest and
        it is the held target, while the joints' limits stay those of the
        spec's rest pose. ``velocity`` (m/s) and ``angular_velocity`` (rad/s,
        about the world axes) start the bones moving: one vector for every
        bone or a row a bone, as a body handed over from an animation
        mid-stride moves. With ``queryable`` False rays, sweeps and overlaps
        pass through the bones (:attr:`Body.queryable`); with
        ``blocks_characters`` False the characters' capsules pass through
        them, as they pass bodies added with that option. The bones are bodies
        (:attr:`Ragdoll.bones`) from the call on; the world holds them from the
        next tick. Raises :class:`~OpenGLContext.physics.engine.EngineUnavailable`
        on an engine without ragdolls.
        """
        self._require('ragdolls')
        if not isinstance(spec, RagdollSpec):
            raise TypeError('a ragdoll is made from a RagdollSpec, not %r' % (spec,))
        made_mode = RagdollMode.coerce(mode)
        self._check_room(len(spec))
        place = tuple(float(v) for v in vector(position, 'position'))
        turn = np.asarray(rotation, dtype='d').reshape(4)
        if not (np.isfinite(turn).all() and np.linalg.norm(turn) > 0.0):
            raise ValueError('rotation is a quaternion of finite, non-zero length')
        turn = turn / np.linalg.norm(turn)
        count = len(spec)
        held = None if pose is None else (pose_rows(pose[0], count, 4, 'rotations'),
                                          pose_rows(pose[1], count, 3, 'translations'))
        rotations, translations = (None, None) if held is None else held
        places, turns = forward_kinematics(spec, rotations, translations, position=place,
                                           rotation=turn)
        moving = (_bone_rows(velocity, count, 'velocity'),
                  _bone_rows(angular_velocity, count, 'angular_velocity'))
        bones = []
        for row, bone in enumerate(spec.bones):
            uid = next(self._uids)
            proxy = (Proxy.capsule(max(bone.length - 2.0 * bone.radius, 0.0), bone.radius)
                     if bone.length > 2.0 * bone.radius else Proxy.sphere(bone.radius))
            body = Body(self, uid, 'dynamic', None, proxy, places[row],
                        quat_to_vrml_rotation(turns[row]), float(bone.mass),
                        spec.linear_damping, spec.angular_damping, spec.gravity_factor)
            self._bodies[uid] = body
            self._movers.append(body)
            bones.append(body)
        ragdoll = Ragdoll(self, next(self._ragdoll_ids), spec, bones, made_mode)
        for body in bones:
            self._ragdoll_of[body.uid] = ragdoll
        if not self._closed:
            # The world builds the bones at rest; a start puts them in the pose and sets them
            # moving in the same tick's commands.
            still = held is None and all(rows is None for rows in moving)
            start = None if still else (places, turns, *moving)
            self._send(Command('ragdoll', 0, (
                ragdoll.id, tuple(body.uid for body in bones), spec, place,
                tuple(float(v) for v in turn), made_mode,
                self.filters.index(collision_filter), start), next(self._seq)))
            self._ensure_started()
            if not blocks_characters:
                uids = [body.uid for body in bones]
                self._passable.update(uids)
                self._let_characters_through(*uids)
        if held is not None:
            ragdoll.set_pose(held[0], held[1])
        if not queryable:
            for body in bones:
                body.queryable = False
        return ragdoll

    @property
    def ragdolls(self) -> tuple[Ragdoll, ...]:
        """The ragdolls in the world, in the order they were added."""
        seen: dict[int, Ragdoll] = {}
        for ragdoll in self._ragdoll_of.values():
            seen.setdefault(ragdoll.id, ragdoll)
        return tuple(seen[key] for key in sorted(seen))

    def ragdoll_of(self, body: Body) -> Ragdoll | None:
        """The ragdoll ``body`` is a bone of, or None."""
        return self._ragdoll_of.get(body.uid)

    def _ragdoll_command(self, ragdoll: Ragdoll, op: str, *args: Any) -> None:
        if ragdoll.alive and not self._closed:
            self._send(Command(op, 0, (ragdoll.id, *args), next(self._seq)))

    def _remove_ragdoll(self, ragdoll: Ragdoll) -> None:
        """Take ``ragdoll`` and its bones out; from the stepping thread the render thread's tables
        let go of them in the next :meth:`frame`."""
        if not ragdoll.alive:
            return
        ragdoll.alive = False
        for body in ragdoll.bones:
            body.alive = False
        self._drop_vehicles(lambda vehicle: not vehicle.chassis.alive)
        seq = 0
        if not self._closed:
            seq = next(self._seq)
            self._send(Command('ragdoll_remove', 0, (ragdoll.id,), seq))
        if self._engine.on_engine_thread():
            self.render.call(self._forget_ragdoll, ragdoll, seq)
        else:
            self._forget_ragdoll(ragdoll, seq)

    def _forget_ragdoll(self, ragdoll: Ragdoll, seq: int) -> None:
        """Let go of removed ``ragdoll``'s bones in the render thread's tables."""
        self._unpass(*(body.uid for body in ragdoll.bones))
        for body in ragdoll.bones:
            self._ragdoll_of.pop(body.uid, None)
            self._forget(body, seq)

    def add_soft_body(self, spec: SoftBodySpec, position: Any = (0.0, 0.0, 0.0),
                      rotation: Any = (0.0, 0.0, 0.0, 1.0), pins: Any = None,
                      pin_bodies: Any = None, collision_filter: Any = None) -> SoftBody:
        """Put a soft body in the world, its vertices placed by ``position`` and ``rotation``.

        ``pins`` is (vertices, points): each vertex is held at its point, a
        world position, or a point in the frame of the body at the same index
        of ``pin_bodies`` (one body for all; None for the world).
        ``collision_filter`` is a filter's name or definition. Raises
        :class:`~OpenGLContext.physics.engine.EngineUnavailable` on an engine
        without soft bodies.
        """
        self._require('soft_bodies')
        if not isinstance(spec, SoftBodySpec):
            raise TypeError('a soft body is made from a SoftBodySpec, not %r' % (spec,))
        self._check_room(1)
        place = tuple(float(v) for v in vector(position, 'position'))
        turn = np.asarray(rotation, dtype='d').reshape(4)
        if not (np.isfinite(turn).all() and np.linalg.norm(turn) > 0.0):
            raise ValueError('rotation is a quaternion of finite, non-zero length')
        turn = turn / np.linalg.norm(turn)
        uid = next(self._uids)
        body = Body(self, uid, 'soft', None, None, np.asarray(place),
                    quat_to_vrml_rotation(turn), spec.total_mass(), spec.linear_damping, 0.0,
                    spec.gravity_factor)
        self._bodies[uid] = body
        handle = SoftBody(self, body, spec)
        handle._pose = (np.asarray(place), turn)
        vertices, points = pins if pins is not None else ((), np.zeros((0, 3)))
        indices, places, owners = self._pin_rows(handle, vertices, points, pin_bodies)
        if not self._closed:
            self._send(Command('soft_body', uid, (
                spec, place, tuple(float(v) for v in turn), (indices, places, owners),
                self.filters.index(collision_filter)), next(self._seq)))
            self._ensure_started()
        return handle

    def add_soft_mesh(self, mesh: Any, position: Any = (0.0, 0.0, 0.0),
                      rotation: Any = (0.0, 0.0, 0.0, 1.0), pins: Any = None,
                      pin_bodies: Any = None, collision_filter: Any = None,
                      **values: Any) -> SoftMesh:
        """Make a soft body of a mesh's triangles, and keep the mesh's vertices where it moves them.

        ``mesh`` is a :class:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh`, or a
        ``Shape`` drawing one; its vertices are welded by position. ``pins``
        name the mesh's own vertices. ``values`` are
        :class:`~OpenGLContext.physics.softbodies.SoftBodySpec` fields
        (``mass``, ``compliance``, ``pressure``, ``vertex_radius``...). Every
        :meth:`frame` writes the vertices the world moved into the mesh; see
        :mod:`OpenGLContext.physics.softmesh`.
        """
        geometry = getattr(mesh, 'geometry', None)
        target = geometry if geometry is not None and hasattr(geometry, 'set_vertices') else mesh
        if not hasattr(target, 'set_vertices'):
            raise TypeError('a soft mesh is made from a PBRMesh or a Shape drawing one, not %r'
                            % (mesh,))
        made = SoftMesh.build(self, target, position, rotation, pins=pins, pin_bodies=pin_bodies,
                              collision_filter=collision_filter, **values)
        self._soft_meshes.append(made)
        return made

    def _forget_soft_mesh(self, soft_mesh: SoftMesh) -> None:
        if soft_mesh in self._soft_meshes:
            self._soft_meshes.remove(soft_mesh)

    def _sync_soft_meshes(self) -> bool:
        """Write each soft mesh the world moved; whether any was written."""
        wrote = False
        for soft_mesh in list(self._soft_meshes):
            if not soft_mesh.soft.alive:
                self._soft_meshes.remove(soft_mesh)
                continue
            wrote = soft_mesh.sync() or wrote
        return wrote

    def _pin_rows(self, soft: SoftBody, vertices: Any, points: Any,
                  bodies: Any) -> tuple[np.ndarray, np.ndarray, list[int | None]]:
        """Pins as the engine takes them: vertex indices, points, and the uid of each pin's body or None."""
        indices = np.ascontiguousarray(vertices, dtype=np.int64).reshape(-1)
        if len(indices) and (indices.min() < 0 or indices.max() >= len(soft.spec)):
            raise ValueError('a pinned vertex is one of the %d the body has' % len(soft.spec))
        places = np.asarray(points, dtype='d').reshape(len(indices), 3)
        if not np.isfinite(places).all():
            raise ValueError('pin points are finite')
        if bodies is None or isinstance(bodies, Body):
            owners = [bodies] * len(indices)
        else:
            owners = list(bodies)
            if len(owners) != len(indices):
                raise ValueError('one body (or None) a pinned vertex')
        return indices, places, [None if one is None else one.uid for one in owners]

    def _soft_command(self, soft: SoftBody, op: str, *args: Any) -> None:
        if not soft.alive or self._closed:
            return
        if op == 'soft_pins':
            args = self._pin_rows(soft, *args)
        self._send(Command(op, soft.uid, args, next(self._seq)))

    def _soft_frame(self, soft: SoftBody) -> SoftBodyFrame | None:
        return self._engine.soft_body_frame(soft.uid) if soft.alive else None

    def _soft_rest(self, soft: SoftBody) -> np.ndarray:
        from OpenGLContext.physics.ragdolls import quat_rotate  # noqa: PLC0415 beside its one use
        place, turn = soft._pose
        out: np.ndarray = quat_rotate(turn, soft.spec.positions) + place
        return out

    def note_render_cost(self, kind: str, seconds: float) -> None:
        """Count render-thread time spent on ``kind`` (``'ragdolls'`` or ``'soft bodies'``) this frame."""
        self._render_costs[kind] = self._render_costs.get(kind, 0.0) + float(seconds)

    def deformable_costs(self) -> dict[str, float]:
        """The ragdolls and soft bodies, and what they cost: counts, and milliseconds.

        ``'ragdolls ms'`` and ``'soft bodies ms'`` are the world thread's mean
        a tick; ``'ragdolls draw ms'`` and ``'soft bodies draw ms'`` the
        render thread's mean a frame, posing skins and uploading vertices,
        since the last call. Empty on an engine with neither.
        """
        found = dict(self._engine.world_costs())
        if not found:
            return found
        frames = max(self._cost_frames, 1)
        for kind, spent in self._render_costs.items():
            found['%s draw ms' % kind] = spent * 1e3 / frames
            self._render_costs[kind] = 0.0
        self._cost_frames = 0
        return found

    def remove(self, body: Body) -> None:
        """Take ``body`` out of the world, with its joints and any vehicle on it. Removing twice is harmless.

        From a physics callback the world drops the body at once and the
        service's own tables let go of it in the next :meth:`frame`.
        """
        if not body.alive:
            return
        ragdoll = self._ragdoll_of.get(body.uid)
        if ragdoll is not None:
            raise ValueError('%r is a bone of %r: remove the ragdoll' % (body, ragdoll))
        body.alive = False
        self._drop_vehicles(lambda vehicle: vehicle.chassis is body)
        on_worker = self._engine.on_engine_thread()
        if on_worker:
            self.render.call(self._unpass, body.uid)
        else:
            self._unpass(body.uid)
        seq = 0
        if not self._closed:
            seq = next(self._seq)
            self._send(Command('remove', body.uid, (), seq))
        if on_worker:
            self.render.call(self._forget, body, seq)
        else:
            self._forget(body, seq)

    def _drop_vehicles(self, gone: Callable[[Vehicle], bool]) -> None:
        """Mark dead and let go of the vehicles ``gone`` answers True for, whose chassis the world removes."""
        with self._vehicles_lock:
            for vehicle in [one for one in self._vehicles.values() if gone(one)]:
                vehicle.alive = False
                del self._vehicles[vehicle.uid]

    def _unpass(self, *uids: int) -> None:
        """Have the characters' controllers stop walking through the bodies ``uids``."""
        passed = [uid for uid in uids if uid in self._passable]
        if not passed:
            return
        for character in self._characters:
            character._controller.ignore.difference_update(passed)
        self._passable.difference_update(passed)

    def _forget(self, body: Body, seq: int) -> None:
        """Let go of removed ``body`` in the render thread's tables; ``seq`` is its removal's
        sequence, after which its handlers end, or 0 to end them now."""
        if seq:
            self._gone.append((seq, body.uid))
        else:
            self.handlers.forget_body(body.uid)
        if body.derived:
            self.scenery.release(body.node)
        self._bodies.pop(body.uid, None)
        self._unqueried.discard(body.uid)
        if body.node is not None and self._by_node.get(body.node) is body:
            del self._by_node[body.node]
        if body in self._movers:
            self._movers.remove(body)
            row = None if self._posed_rows is None else self._posed_rows.get(body.uid)
            if row is not None:
                self._pose_rows[row] = None
        self._retired[body.uid] = body
        while len(self._retired) > RETIRED_KEPT:
            self._retired.popitem(last=False)

    def body_for(self, node: Any, within: Any = None) -> Body | None:
        """The body of ``node``, or None.

        A node with no body of its own answers with the one body under it, when
        there is exactly one: the scenery body of the shape a glTF node holds.
        With ``within``, a node under it, the nearest ancestor on the way down
        that has a body answers for a node that has none.
        """
        found = self._by_node.get(node)
        if found is not None:
            return found
        if within is not None:
            path = _path_to(within, node)
            for ancestor in reversed(path or ()):
                found = self._by_node.get(ancestor)
                if found is not None:
                    return found
        below = self.bodies_in(node)
        return below[0] if len(below) == 1 else None

    def bodies_in(self, group: Any) -> list[Body]:
        """The bodies of the nodes at and under ``group``, in the order they are met."""
        found: list[Body] = []
        stack = [group]
        while stack:
            node = stack.pop()
            body = self._by_node.get(node)
            if body is not None:
                found.append(body)
            stack.extend(reversed(list(getattr(node, 'children', None) or ())))
        return found

    # -- commands ---------------------------------------------------------
    def _command(self, op: str, body: Body, *args: Any) -> int:
        if not body.alive or self._closed:
            return 0
        if body._pending:
            body._deferred.append((op, args))
            return 0
        seq = next(self._seq)
        self._send(Command(op, body.uid, args, seq))
        return seq

    def set_velocities(self, bodies: Sequence[Body], velocities: Any) -> None:
        """Make the velocity of each of ``bodies`` the row of ``velocities`` that matches it.

        ``velocities`` is ``(len(bodies), 3)``, metres a second. The same as
        :meth:`Body.set_velocity` for each, in one command: a crowd steering a
        hundred bodies a frame pays for one write and not a hundred. A removed
        body is skipped. Raises ValueError for a shape that does not fit or a
        value that is not finite.
        """
        found = np.asarray(velocities, dtype='d')
        if found.shape != (len(bodies), 3):
            raise ValueError('velocity needs a row of 3 numbers for each of %d bodies, not shape %r'
                             % (len(bodies), found.shape))
        if not np.isfinite(found).all():
            raise ValueError('velocity must be finite')
        ready = []
        for index, body in enumerate(bodies):
            if not body.alive:
                continue
            if body._pending:
                body._deferred.append(('velocity', (tuple(found[index].tolist()),)))
            else:
                ready.append(index)
        if ready:
            self._send_world('velocities',
                             np.asarray([bodies[index].uid for index in ready], dtype='i8'),
                             found[ready])

    def set_transforms(self, bodies: Sequence[Body], translations: Any, rotations: Any) -> None:
        """Put each of ``bodies`` at the row of ``translations`` that matches it, turned to the row of ``rotations``.

        ``translations`` is ``(len(bodies), 3)`` in metres and ``rotations``
        ``(len(bodies), 4)``, an axis and an angle in radians. The same as
        :meth:`Body.set_transform` for each, in one command. A removed body is
        skipped. Raises ValueError for a shape that does not fit or a value
        that is not finite.
        """
        places, turns = np.array(translations, dtype='d'), np.array(rotations, dtype='d')
        for name, found, width in (('translation', places, 3), ('rotation', turns, 4)):
            if found.shape != (len(bodies), width):
                raise ValueError('%s needs a row of %d numbers for each of %d bodies, not shape %r'
                                 % (name, width, len(bodies), found.shape))
            if not np.isfinite(found).all():
                raise ValueError('%s must be finite' % (name,))
        ready = []
        for index, body in enumerate(bodies):
            if not body.alive:
                continue
            if body._pending:
                body.set_transform(places[index], turns[index])
            else:
                ready.append(index)
        if not ready or self._closed:
            return
        seq = next(self._seq)
        self._send(Command('placements', 0, (np.asarray([bodies[index].uid for index in ready], dtype='i8'),
                                             places[ready], vrml_rotations_to_quats(turns[ready])), seq))
        for index in ready:
            body = bodies[index]
            body._placed = (seq, places[index], turns[index])
            body._position, body._axis_angle = places[index], turns[index]

    def _send(self, command: Command) -> None:
        """Send ``command`` to the engine and keep the specs in step.

        The specs belong to the render thread: a command made on the stepping
        thread is applied to the world at once and to them in the next
        :meth:`frame`.
        """
        if self._engine.on_engine_thread():
            self._engine.submit(command)
            self.render.call(self._record, command)
            return
        try:
            self._record(command)
        finally:
            self._engine.submit(command)

    def _send_record(self, command: Command) -> None:
        """Bring the specs to ``command`` on the render thread, without sending it to the engine."""
        if self._engine.on_engine_thread():
            self.render.call(self._record, command)
        else:
            self._record(command)

    def _record(self, command: Command) -> None:
        """Bring the specs to what ``command`` makes of the world."""
        if command.op == 'add':
            self._specs[command.uid] = command.args[0]
        elif command.op == 'add_many':
            self._specs[command.args[0].first] = command.args[0]
        elif command.op == 'remove':
            self._specs.pop(command.uid, None)
        elif command.op == 'place' and isinstance(self._specs.get(command.uid), BodySpec):
            self._specs[command.uid] = self._respec_placed(self._specs[command.uid], *command.args)
        elif command.op == 'placements':
            uids, places, turns = command.args
            for uid, place, turn in zip(uids.tolist(), places.tolist(), turns.tolist(), strict=True):
                spec = self._specs.get(uid)
                if isinstance(spec, BodySpec):
                    self._specs[uid] = dataclasses.replace(spec, position=tuple(place), orientation=tuple(turn))
        elif command.op == 'remove_many':
            self._specs.pop(command.args[0], None)
        elif command.op in ('mass', 'body_material') and isinstance(
                self._specs.get(command.uid), BodySpec):
            spec = self._specs[command.uid]
            self._specs[command.uid] = (
                dataclasses.replace(spec, motion=dataclasses.replace(spec.motion,
                                                                     mass=command.args[0]))
                if command.op == 'mass' else dataclasses.replace(spec, material=command.args[0]))

    @staticmethod
    def _respec_placed(spec: BodySpec, translation: Any, axis_angle: Any) -> BodySpec:
        """``spec`` with the pose a 'place' command gives."""
        position = spec.position if translation is None else tuple(translation)
        orientation = spec.orientation if axis_angle is None else tuple(
            vrml_rotation_to_quat(np.asarray(axis_angle, dtype='d')))
        return dataclasses.replace(spec, position=position, orientation=orientation)

    def _send_world(self, op: str, *args: Any) -> None:
        if not self._closed:
            self._send(Command(op, 0, args, next(self._seq)))

    def post(self, function: Callable[..., Any], *arguments: Any) -> None:
        """Call ``function(*arguments)`` on the stepping thread before the next step; returns None.

        What it does to bodies through their handles takes effect at once, as
        in an :meth:`on_step` function.
        """
        self._send_world('post', function, arguments)

    def flush(self) -> None:
        """Apply the commands waiting for the world now, without stepping it.

        An inline or standalone service applies a write at the start of its next
        step; code that reads the world between steps calls this first to see
        the writes it has just made. A service whose thread is running applies
        them on that thread, and this leaves them there. A Jolt world applies
        commands only at the start of a tick, so this does nothing there.
        """
        self._engine.flush()

    def drop_remainder(self) -> None:
        """Forget the time carried over toward the next step.

        An inline or standalone service steps whole ticks and carries what is
        left of a frame to the next; a game that starts something afresh calls
        this so the leftover is not simulated into it.
        """
        self._send_world('drop_remainder')

    # -- the frame ----------------------------------------------------------
    def step(self, dt: float) -> None:
        """Advance the world by ``dt`` seconds by hand, for a service nothing else steps.

        An exception step code raised is raised from here where the
        definition's ``handlerErrors`` is ``raise``.
        """
        self._engine.step(_frame_time(dt))
        self._raise_handler_error()

    def frame(self, dt: float) -> bool:
        """Do the render thread's share of one frame; True if the scene changed or is still moving.

        Takes what the engine has published, writes poses onto the nodes of
        bodies that move, delivers events to render-thread handlers and applies
        the scene changes handlers queued from the stepping thread. A world in
        lockstep runs the ticks ``dt`` owes first.

        The world thread moves each framed character inside each tick, with
        the moves set before it; the frame animates the characters and draws
        them between their last two ticks.

        ``dt`` is in seconds; a negative one adds no time, one past
        ``maxCatchUp`` adds that much, and one that is not a number raises
        ValueError. Where the definition's ``handlerErrors`` is ``raise``, the
        first exception a handler, step code or a posted function raised since
        the last frame is raised once this frame's work is done.
        """
        dt = _frame_time(dt)
        if not self._enabled or self._closed:
            if not self._closed:
                self._pump_cooked()
            self.render.apply()
            return False
        if self._awaiting_scenery and not self._scenery_joined():
            self.render.apply()
            return True
        if self._pinned and self._outstanding:
            self._wait_for_scenery()
        self._pump_cooked()
        self._raise_worker_error()
        out = self._engine.collect(dt)
        self._cost_frames += 1
        if self._overlay is not None and self._mount is not None:
            # Mounted again where the scene drawn has changed since.
            self._mount(self._overlay.root, True)
        if out.snapshot is not None:
            self._snapshot = out.snapshot
            self._write_poses(out.snapshot)
            if self._overlay is not None:
                self._overlay.update()
            moving = out.snapshot.awake & (out.snapshot.dynamic | (
                np.abs(out.snapshot.linear_velocity).sum(axis=1) > 0.0))
            self._awake = bool(moving.any())
        for handle in list(self._sources):
            self._guarded(handle, handle.update)
        walking = False
        steps, alpha = self._character_steps(dt)
        step = self._engine.step_dt
        for character in list(self._characters):
            if character.framed:
                self._guarded(character, character._frame, steps, step, dt, alpha)
                walking = walking or character.busy
        softened = self._sync_soft_meshes() if self._soft_meshes else False
        if out.events:
            self._dispatch(out.events)
        self._finish_removals()
        applied = self.render.apply()
        self._raise_handler_error()
        return bool(self._awake or applied or walking or softened)

    def _character_steps(self, dt: float) -> tuple[int, float]:
        """The fixed steps the characters owe this frame, and how far through the next one it ends."""
        return self._engine.character_steps(dt)

    def _guarded(self, owner: Any, function: Callable[..., Any], *arguments: Any) -> None:
        """Call ``function(*arguments)`` for ``owner``, a source or a character, in the frame.

        An exception is logged with its traceback, once for each distinct
        failure of each owner, and the frame goes on to the next.
        """
        try:
            function(*arguments)
        except Exception as error:  # noqa: BLE001 one owner's failure leaves the others framed
            signature = (type(error), str(error))
            if self._failures.get(owner) != signature:
                self._failures[owner] = signature
                log.exception('%r failed in the physics frame', owner)

    def _finish_removals(self) -> None:
        """End the handlers of the bodies the world has now removed and told its last events of."""
        if not self._gone:
            return
        applied = 0 if self._snapshot is None else self._snapshot.applied_seq
        waiting = []
        for seq, uid in self._gone:
            if seq <= applied:
                self.handlers.forget_body(uid)
            else:
                waiting.append((seq, uid))
        self._gone = waiting

    def _write_poses(self, snapshot: Snapshot) -> bool:
        """Write the pose of each body whose row ``snapshot`` lists as changed onto its node.

        A body placed by a command the snapshot does not include yet keeps the
        pose it was placed at, and is looked at again in the next frame.
        """
        table = self._pose_table(snapshot)
        changed = snapshot.changed_since(self._posed_version)
        self._posed_version = snapshot.version
        rows: Iterable[int] = range(len(table)) if changed is None else changed.tolist()
        held, self._held = self._held, []
        if held:
            rows = sorted(set(rows).union(held))
        applied = snapshot.applied_seq
        nodes, written = [], []
        for row in rows:
            body = table[row]
            if body is None:
                continue
            placed = body._placed
            if placed is not None:
                if applied < placed[0]:
                    self._held.append(row)
                    continue
                body._placed = None
            if body.node is None:
                continue
            nodes.append(body.node)
            written.append(row)
        if not nodes:
            return False
        take = np.asarray(written, dtype=np.intp)
        write_poses(nodes, snapshot.position[take], snapshot.axis_angle[take])
        return True

    def _pose_table(self, snapshot: Snapshot) -> list[Body | None]:
        """The body at each row of ``snapshot``; None for a row of no body here.

        Within one layout a body keeps its row and new bodies take rows at the
        end, which are all this looks up; a new layout is read whole.
        """
        rows = snapshot.rows
        if self._posed_rows is rows:
            return self._pose_rows
        count = len(snapshot.position)
        if self._posed_rows is not None and snapshot.layout == self._posed_layout:
            table = self._pose_rows
            start = len(table)
            table.extend([None] * (count - start))
            # New bodies are the last entries of the table, in the order of their rows.
            for uid, row in reversed(rows.items()):
                if row < start:
                    break
                table[row] = self._bodies.get(uid)
            self._posed_rows = rows
            return table
        made: list[Body | None] = [None] * count
        for body in self._movers:
            at = rows.get(body.uid)
            if at is not None:
                made[at] = body
        self._pose_rows, self._posed_rows, self._posed_layout = made, rows, snapshot.layout
        self._posed_version = None
        self._held = []
        return made

    # -- reading ----------------------------------------------------------
    def poses(self, bodies: Iterable[Body | int], interpolated: bool = True) -> Poses:
        """The poses, velocities and masses of ``bodies`` (handles or uids), a row each in that order.

        Read on the render thread, a body that moves is where the frame draws
        it, part of the way into the next step; ``interpolated=False`` gives
        where the last step left it. Read on the stepping thread, in an
        :meth:`on_step` function, the world answers as it stands. Raises
        KeyError for a uid the service does not hold.
        """
        found = [self._held_body(one) for one in bodies]
        if not found:
            return Poses.empty()
        count = len(found)
        position, orientation = np.empty((count, 3)), np.empty((count, 4))
        velocity, spin = np.empty((count, 3)), np.empty((count, 3))
        asleep = np.zeros(count, dtype=bool)
        rest = self._gather(found, interpolated, position, orientation, velocity, spin, asleep)
        for row in rest:
            state = self._state(found[row], interpolated)
            position[row] = state.position
            orientation[row] = vrml_rotation_to_quat(np.asarray(state.axis_angle, dtype='d'))
            velocity[row], spin[row] = state.velocity, state.angular_velocity
            asleep[row] = state.asleep
        return Poses(np.array([body.uid for body in found], dtype='i8'), position, orientation,
                     velocity, spin, np.array([body.mass for body in found], dtype='d'), asleep)

    def _held_body(self, given: Body | int) -> Body:
        if isinstance(given, Body):
            return given
        found = self._body_of(int(given))
        if found is None:
            raise KeyError('no body has uid %r in this service' % (given,))
        return found

    def _gather(self, bodies: Sequence[Body], interpolated: bool, position: np.ndarray,
                orientation: np.ndarray, velocity: np.ndarray, spin: np.ndarray,
                asleep: np.ndarray) -> list[int]:
        """Fill the rows of ``bodies`` the world or the snapshot lists, in bulk; the rows left to fill.

        A body placed by a write the world has not applied yet is left, so its
        row is read as :attr:`Body.position` reads it.
        """
        snapshot = self._snapshot
        rest = []
        if self._engine.on_engine_thread():
            found = self._engine.live_poses([body.uid for body in bodies])
            for row, body in enumerate(bodies):
                live = found.get(body.uid)
                if live is None:
                    rest.append(row)
                    continue
                position[row], orientation[row] = live.position, live.orientation
                velocity[row], spin[row] = live.velocity, live.angular_velocity
                asleep[row] = live.asleep
            return rest
        table: dict[int, int] = {} if snapshot is None else snapshot.rows
        rows, wanted = [], []
        for row, body in enumerate(bodies):
            at = table.get(body.uid)
            if at is None or body._placed is not None:
                rest.append(row)
            else:
                rows.append(row)
                wanted.append(at)
        if rows:
            take = np.asarray(wanted, dtype='i8')
            assert snapshot is not None
            places = (snapshot.step_position if not interpolated
                      and snapshot.step_position is not None else snapshot.position)
            turns = (snapshot.step_orientation if not interpolated
                     and snapshot.step_orientation is not None else snapshot.orientation)
            position[rows] = places[take]
            orientation[rows] = turns[take]
            velocity[rows] = snapshot.linear_velocity[take]
            spin[rows] = snapshot.angular_velocity[take]
            asleep[rows] = ~snapshot.awake[take] & snapshot.dynamic[take]
        return rest

    def _state(self, body: Body, interpolated: bool = True) -> _State:
        state = (self._live_state(body) if self._engine.on_engine_thread()
                 else self._published_state(body, interpolated))
        placed = body._placed
        if placed is not None and (placed[0] == 0 or self._snapshot is None
                                   or self._snapshot.applied_seq < placed[0]):
            position = state.position if placed[1] is None else placed[1]
            axis_angle = state.axis_angle if placed[2] is None else placed[2]
            return _State(position, axis_angle, state.velocity, state.angular_velocity,
                          state.asleep)
        return state

    def _live_state(self, body: Body) -> _State:
        live = self._engine.live_poses([body.uid]).get(body.uid)
        if live is None:
            return self._published_state(body)
        return _State(live.position, live.axis_angle, live.velocity,
                      live.angular_velocity, live.asleep)

    def _published_state(self, body: Body, interpolated: bool = True) -> _State:
        snapshot = self._snapshot
        row = None if snapshot is None else snapshot.rows.get(body.uid)
        if snapshot is None or row is None:
            return _State(body._position, body._axis_angle, _ZERO3, _ZERO3, False)
        position, axis_angle = snapshot.position[row], snapshot.axis_angle[row]
        if not interpolated and snapshot.step_position is not None:
            position = snapshot.step_position[row]
            assert snapshot.step_orientation is not None
            axis_angle = np.asarray(quat_to_vrml_rotation(snapshot.step_orientation[row]),
                                    dtype='d')
        return _State(position, axis_angle,
                      snapshot.linear_velocity[row], snapshot.angular_velocity[row],
                      not bool(snapshot.awake[row]) and bool(snapshot.dynamic[row]))

    def _joint_reading(self, joint: Joint) -> tuple[float, ...]:
        """``joint``'s readings: live inline and on the stepping thread, else the last published."""
        return self._engine.joint_reading(joint, self._snapshot)


    # -- state ------------------------------------------------------------
    def save_state(self) -> bytes:
        """The bodies' and joints' state as bytes, read between steps, for :meth:`restore_state`.

        Characters, the step count and commands still waiting are not part of
        it.
        """
        return self._engine.save_state()

    def restore_state(self, data: bytes) -> None:
        """Put the bodies and joints back as :meth:`save_state` found them, from the next step.

        The world must hold the bodies it held when the state was saved; one
        that does not keeps its own state.
        """
        self._engine.restore_state(data)

    # -- tick-exact code ----------------------------------------------------
    def on_step(self, function: Callable[[StepView], Any]) -> StepHook:
        """Call ``function(view)`` on the stepping thread after every fixed step; returns its hook.

        ``view`` is a :class:`~OpenGLContext.physics.stepview.StepView`: the
        step, :meth:`poses` and the queries as the world stands. Writes made
        through body handles in ``function`` take effect at once. The world
        keeps stepping while a hook is registered; ``hook.cancel()`` removes it.
        A function that raises is logged once and called again at the next step.
        """
        hook = StepHook(function)
        self._step_hooks.append(hook)
        self._ensure_started()
        self._engine.callbacks_changed()
        return hook

    def _run_step_hooks(self, step: Step) -> None:
        if not self._step_hooks:
            return
        view = StepView(self, step)
        for hook in list(self._step_hooks):
            if hook.cancelled:
                self._step_hooks.remove(hook)
                continue
            try:
                hook.function(view)
            except Exception as error:
                if not hook.failed:
                    hook.failed = True
                    log.exception('physics step hook %r failed', hook.function)
                self._handler_failed(error)

    def _step_hooks_want_steps(self) -> bool:
        return any(not hook.cancelled for hook in self._step_hooks)

    # -- queries ---------------------------------------------------------
    def _skipped(self, skip: Any) -> set[int]:
        """The uids a query passes through: ``skip``'s and every body that is not queryable."""
        skipped = set(self._unqueried)
        if skip is not None:
            bodies = [skip] if isinstance(skip, Body) else list(skip)
            skipped.update(body.uid for body in bodies)
        return skipped

    def raycast(self, origin: Any, direction: Any, max_distance: float = 100.0,
                skip: Any = None) -> Hit | None:
        """What a ray from ``origin`` along ``direction`` meets first, or None.

        Answers in the call, from the world as the last tick left it. ``skip``
        is a body, or a list of them, the ray passes through.
        """
        found = self._engine.raycast(origin, direction, float(max_distance), self._skipped(skip))
        return None if found is None else self._hit(found)

    def raycast_many(self, origins: Any, directions: Any, max_distance: float = 100.0,
                     skip: Any = None) -> list[Hit | None]:
        """Several rays at once, each answered as :meth:`raycast` would answer it."""
        found = self._engine.raycast_many(origins, directions, float(max_distance),
                                          self._skipped(skip))
        return [None if one is None else self._hit(one) for one in found]

    def line_of_sight(self, start: Any, end: Any, skip: Any = None) -> bool:
        """Whether no body lies between the points ``start`` and ``end``.

        A body past ``end`` does not block the view. ``skip`` is a body, or a list
        of them, the line passes through.
        """
        first = np.asarray(start, dtype='d')
        second = np.asarray(end, dtype='d')
        gap = second - first
        distance = float(np.linalg.norm(gap))
        if distance < 1e-12:
            return True
        return self.raycast(first, gap, distance, skip=skip) is None

    def _hit(self, found: Any) -> Hit:
        uid = found.uid
        return Hit(None if uid is None else self._body_of(uid), np.asarray(found.point),
                   np.asarray(found.normal), float(found.distance), int(found.triangle))

    def sweep_sphere(self, origin: Any, direction: Any, distance: float, radius: float,
                     skip: Any = None) -> float | None:
        """How far a sphere of ``radius`` travels along ``direction`` before it touches a body.

        None where it travels ``distance`` clear; 0 where it starts inside a body.
        """
        return self._engine.sweep_sphere(origin, direction, float(distance), float(radius),
                                         self._skipped(skip))

    def overlap(self, proxy: Any, translation: Any, rotation: Any = None,
                skip: Any = None, triggers: bool = False) -> list[Body]:
        """The bodies a shape overlaps when placed at ``translation``, turned by ``rotation``.

        ``proxy`` is a :class:`Proxy`; ``rotation`` is an axis and an angle. The answer lists solid bodies, or
        with ``triggers=True`` the trigger volumes the shape is in.
        """
        if not isinstance(proxy, Proxy):
            raise TypeError('overlap takes a Proxy, not %r' % (proxy,))
        quaternion = (np.array([0.0, 0.0, 0.0, 1.0]) if rotation is None
                      else vrml_rotation_to_quat(rotation))
        found = self._engine.overlap(proxy, translation, quaternion, self._skipped(skip), triggers)
        bodies = [self._body_of(uid) for uid in found]
        return [body for body in bodies if body is not None]

    # -- events -------------------------------------------------------------
    def addEventHandler(self, event: str, function: Callable[..., Any] | None = None,
                        **filters: Any) -> Handler | None:
        """Call ``function`` for each ``event`` that happens to any body.

        See :meth:`Body.addEventHandler <OpenGLContext.physics.body.Body.addEventHandler>`
        for the events and filters. ``'before-step'`` and ``'after-step'`` call
        ``function(step)`` around every fixed step and need a function marked
        :func:`~OpenGLContext.physics.callbacks.physics_callback`.
        """
        return self._add_handler(event, function, None, **filters)

    def _add_handler(self, event: str, function: Callable[..., Any] | None,
                     bodies: Iterable[Body] | None, **filters: Any) -> Handler | None:
        unknown = set(filters) - {'above', 'other'}
        if unknown:
            raise TypeError('unknown filter %s' % ', '.join(sorted(unknown)))
        uids = None if bodies is None else [body.uid for body in bodies]
        if function is None:
            for handler in self.handlers.named(event, uids):
                handler.cancel()
            return None
        if event in STEP_EVENTS and not is_physics_callback(function):
            raise ValueError('%s handlers run inside the step; mark the function with '
                             '@physics_callback' % event)
        other = filters.get('other')
        other_uids = None
        if other is not None:
            other_uids = [other.uid] if isinstance(other, Body) else [item.uid for item in other]
        handler = Handler(event, function, uids, other_uids, float(filters.get('above', 0.0)))
        self.handlers.add(handler)
        self._report_for(handler)
        self._engine.callbacks_changed()
        return handler

    def _take_sound(self, body: Body) -> None:
        """Have the world report strikes on ``body`` where its material now has a sound."""
        if self.materials.sound_of(body.material) is not None:
            self._send_world('logging', True)
            self._command('report', body, True)

    def _report_for(self, handler: Handler) -> None:
        if handler.event in STEP_EVENTS:
            return
        self._send_world('logging', True)
        if handler.kind == 'state':
            self._send_world('state_events', True)
            return
        if handler.bodies is None:
            self._send_world('report_all', True)
        else:
            for uid in handler.bodies:
                if uid in self._bodies:
                    self._command('report', self._bodies[uid], True)
        if handler.phase in ('persist', 'stay'):
            self._send_world('persist', True)

    def _collision(self, event: PhysicsEvent, side: int) -> Collision:
        first, second = self._body_of(event.a), self._body_of(event.b)
        mine, theirs = (first, second) if side == 0 else (second, first)
        if event.kind == 'contact':
            normal = -event.normal if side == 0 else event.normal
        else:
            normal = _ZERO3
        return Collision(
            event.kind, event.phase, mine, theirs, getattr(mine, 'node', None),
            getattr(theirs, 'node', None), event.point, normal, event.approach, event.impulse,
            event.friction_impulse, event.slip, event.depth, event.time, event.solved,
            event.reason, event.payload, event, event.step)

    def _body_of(self, uid: int | None) -> Body | None:
        if uid is None:
            return None
        found = self._bodies.get(uid)
        return found if found is not None else self._retired.get(uid)

    def _strike(self, event: PhysicsEvent) -> None:
        """Play the sound of a material where a body of it is struck hard enough."""
        if event.kind != 'contact' or event.phase != 'begin' or event.approach <= SOUND_SPEED:
            return
        for uid in (event.a, event.b):
            body = self._body_of(uid)
            sound = self.materials.sound_of(getattr(body, 'material', None))
            if sound is not None and self._audio is not None:
                self._audio().play(sound, at=tuple(float(v) for v in event.point),
                                   gain=min(1.0, float(event.approach) / SOUND_FULL))
                return

    def _journal(self, event: PhysicsEvent) -> None:
        """Write ``event`` to the session journal: what happened, to which bodies, and when."""
        name = NAME_OF.get((event.kind, event.phase))
        if name is None or self._mark is None:
            return
        fields: dict[str, Any] = {'step': event.step, 'time': round(float(event.time), 6),
                                  'a': self._label(event.a)}
        if event.b is not None:
            fields['b'] = self._label(event.b)
        if event.kind == 'contact':
            fields['approach'] = round(float(event.approach), 4)
            fields['impulse'] = round(float(event.impulse), 3)
        self._mark('physics-' + name, **fields)

    def _label(self, uid: int) -> str:
        """How the journal names a body: its node's DEF name, else the order it was added in."""
        body = self._body_of(uid)
        given = getattr(getattr(body, 'node', None), 'DEF', None)
        return str(given) if given else '#%d' % uid

    def _dispatch(self, events: Iterable[PhysicsEvent]) -> None:
        journal = self._mark is not None and self._recording is not None and self._recording()
        sounds = self._audio is not None and self.materials.has_sounds
        for event in events:
            if sounds:
                self._strike(event)
            heard = self.handlers.audience(event, physics=False)
            if journal and (heard or self.handlers.audience(event, physics=True)):
                self._journal(event)
            for handler, side in heard:
                self._call(handler, self._collision(event, side))
        self.handlers.prune()

    def _on_worker_events(self, events: Iterable[PhysicsEvent]) -> None:
        for event in events:
            for handler, side in self.handlers.audience(event, physics=True):
                self._call(handler, self._collision(event, side))

    def _run_step_handlers(self, name: str) -> Callable[[Step], None]:
        def run(step: Step) -> None:
            for handler in self.handlers.of_step(name):
                function = handler.function()
                if function is None:
                    handler.cancel()
                    continue
                self._invoke(handler, function, step)
        return run

    def _call(self, handler: Handler, collision: Collision) -> None:
        function = handler.function()
        if function is None:
            handler.cancel()
            return
        self._invoke(handler, function, collision)

    def _invoke(self, handler: Handler, function: Callable[..., Any], argument: Any) -> None:
        try:
            function(argument)
        except Exception as error:
            if not handler.failed:
                handler.failed = True
                log.exception('physics handler %r failed on %r', function, argument)
            self._handler_failed(error)

    # -- accounting ---------------------------------------------------------
    @property
    def error(self) -> BaseException | None:
        """The exception that stopped the engine's thread, or None."""
        return self._engine.error

    def _raise_worker_error(self) -> None:
        """Raise a RuntimeError from the exception that stopped the worker, in the first frame after it."""
        error = self._engine.error
        if error is not None and error is not self._raised:
            self._raised = error
            raise RuntimeError('the physics worker stopped: %s' % (error,)) from error

    def close(self) -> None:
        """Stop the worker and let go of the bodies. Safe to call twice."""
        if self._closed:
            return
        self._closed = True
        self.show_proxies(False)
        if self._cooker is not None:
            self._cooker.shutdown(wait=False, cancel_futures=True)
        self._engine.close()


def _frame_time(dt: Any) -> float:
    """``dt`` as seconds; ValueError where it is not a number."""
    given = float(dt)
    if math.isnan(given):
        raise ValueError('dt is a time in seconds, not %r' % (dt,))
    return given


def _path_to(root: Any, target: Any) -> list[Any] | None:
    """The nodes from ``root`` down to ``target``, or None when ``target`` is not under it."""
    stack: list[tuple[Any, list[Any]]] = [(root, [root])]
    while stack:
        node, path = stack.pop()
        if node is target:
            return path
        for child in getattr(node, 'children', None) or ():
            stack.append((child, [*path, child]))
    return None


class StaticInstances:
    """Static bodies made together by :meth:`Physics.add_static_instances`."""

    def __init__(self, physics: Physics, first: int, count: int) -> None:
        self.physics = physics
        #: How many bodies there are.
        self.count = count
        self._first = first
        self._alive = True

    def remove(self) -> None:
        """Take every body out of the world. Removing twice is harmless."""
        if self._alive:
            self._alive = False
            self.physics._send_world('remove_many', self._first, self.count)


#: The ``add_*`` options that are numbers, with the bound each must keep.
_NUMBERS = {'mass': 'positive', 'density': 'positive', 'linear_damping': 'non_negative',
            'angular_damping': 'non_negative', 'friction': 'non_negative',
            'restitution': 'non_negative'}


def _checked(options: dict[str, Any]) -> dict[str, Any]:
    """``options`` with each physical value made a finite float or tuple; ValueError naming the
    first that cannot be one."""
    found = dict(options)
    for name, bound in _NUMBERS.items():
        if found.get(name) is not None:
            found[name] = number(found[name], name, **{bound: True})
    if found.get('gravity_factor') is not None:
        found['gravity_factor'] = number(found['gravity_factor'], 'gravity_factor')
    if found.get('translation') is not None:
        found['translation'] = vector(found['translation'], 'translation')
    if found.get('rotation') is not None:
        found['rotation'] = vector(found['rotation'], 'rotation', 4)
    return found


def _not_scenery(group: Any) -> None:
    """Mark each shape under ``group`` as one the world does not collide with.

    A character is its capsule; the model it wears is drawn where the capsule
    is and must not become a static body of its own.
    """
    stack = [group]
    while stack:
        node = stack.pop()
        if getattr(node, 'geometry', None) is not None:
            node.collide = False
        stack.extend(getattr(node, 'children', None) or ())


def _sampled_heights(ground: Any, extent: Any, margin: float = 0.2) -> tuple[float, float]:
    """The lowest and highest height of ``ground`` over ``extent``, from a grid of samples, widened by ``margin``."""
    (x0, z0), (x1, z1) = extent if extent is not None else ((-500.0, -500.0), (500.0, 500.0))
    xs, zs = np.meshgrid(np.linspace(x0, x1, 65), np.linspace(z0, z1, 65))
    heights = np.asarray(ground.sample(xs, zs), dtype='d')
    low, high = float(heights.min()), float(heights.max())
    pad = max(high - low, 1.0) * margin
    return low - pad, high + pad


def _bone_rows(values: Any, count: int, name: str) -> np.ndarray | None:
    """``values``, one vector or a row a bone, as (B, 3) rows; None for None."""
    if values is None:
        return None
    rows = np.asarray(values, dtype='d')
    if rows.shape not in ((3,), (count, 3)) or not np.isfinite(rows).all():
        raise ValueError('%s is a finite vector or one a bone (%d, 3), not shape %s'
                         % (name, count, rows.shape))
    return np.ascontiguousarray(np.broadcast_to(rows, (count, 3)))


def _model_of(model: Any) -> Any:
    """The :class:`CharacterModel` for what ``add_character`` was given as a model, or None."""
    if model is None:
        return None
    from OpenGLContext.character.model import CharacterModel  # noqa: PLC0415 only a character with a body needs it

    if isinstance(model, (bytes, bytearray, str, os.PathLike)):
        return CharacterModel.load(model)
    if hasattr(model, 'sceneGraph') and not hasattr(model, 'mixer'):
        return CharacterModel.from_scene(model)
    return model


def _clip_map_of(animations: Any, model: Any) -> Any:
    """The :class:`ClipMap` ``animations`` names, or None for none."""
    if animations is None or model is None:
        return None
    from OpenGLContext.character.locomotion import ClipMap  # noqa: PLC0415 only a character with a body needs it

    if isinstance(animations, ClipMap):
        return animations
    if animations == 'ual':
        return ClipMap.ual()
    if animations == 'guess':
        return ClipMap.guess(model)
    raise ValueError("animations is a ClipMap, 'ual' or 'guess', not %r" % (animations,))
