"""A crowd's figures as bodies in the physics world, so they meet and turn away.

:class:`~OpenGLContext.character.wander.Wander` decides where each figure wants
to go and knows nothing of the others. :class:`CrowdBodies` gives every figure a
body in a :class:`~OpenGLContext.physics.service.Physics` world: a sphere that
the world carries at the velocity the figure's heading and walk weight ask for.
Two figures that meet are two bodies in contact, the world holds them apart, and
the contact's normal says which way each was pushed. A figure that was walking
into the other turns round it: to the side, and away from the other figure, by
the shortest turn that stops it walking into it. It walks on from there.

The world does three jobs the field's own arithmetic does not:

- it detects the meeting, in its narrow phase, with no pairwise test written
  here;
- it keeps two figures from occupying the same place while they turn;
- it keeps them on the field, through four static walls, so a figure pushed
  by another is not pushed out of it.

The bodies feel no gravity and no friction: the field is flat, a figure's
height is the walker's business, and a body that dragged on the ground would
fight the walk the figure's clips are blended for.

The class holds no GL and reads nothing from the scenegraph, so a field can be
run frame by frame against a world without a window::

    bodies = CrowdBodies(context.physics, field, radius=0.4)
    wander.step(dt, advance=False)
    bodies.collect(wander)       # where the world put them; who to turn away
    bodies.drive(wander, dt)     # the velocities the next step carries them at

:class:`~OpenGLContext.character.wander.WanderingCrowd` makes that sequence
when it is given ``physics=``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from OpenGLContext.physics.proxy import Proxy

if TYPE_CHECKING:
    from OpenGLContext.character.wander import Wander
    from OpenGLContext.physics.body import Body
    from OpenGLContext.physics.events import Collision
    from OpenGLContext.physics.service import Physics

__all__ = ['CrowdBodies']

#: Thickness of the walls round the field, metres. A body is never as deep
#: into a wall as this, whatever speed it arrives at.
WALL = 2.0
#: A velocity the world reports within this of the one asked for, metres a
#: second, is not asked for again.
VELOCITY_TOLERANCE = 1e-3
#: A push shorter than this is a graze the figure is not turned for.
MINIMUM_PUSH = 1e-6
#: How much of a way round is away from what was walked into: 0 turns a
#: figure to run along it, and the larger it is the more the figure backs off.
OUTWARD = 0.5
#: A figure whose heading is within this of straight into a contact has no
#: side to turn to.
HEAD_ON = 1e-3


class CrowdBodies:
    """The bodies of a field's figures, one row each, in the order the field holds them.

    ``physics`` is the world, usually ``context.physics``. ``bounds`` is the
    field ``(x0, x1, z0, z1)``, in metres, that four static walls close in:
    a figure's centre keeps inside it and its body is stopped by a wall
    ``radius`` further out. ``radius`` is the size of a figure's body, in
    metres, so two figures turn away from each other when their centres are
    nearer than twice that. ``mass`` is a figure's, in kilograms, and
    ``acceleration`` how quickly its velocity may change, in metres a second
    each second. ``elevation`` is the height of the ground the figures stand on.

    Figures are given bodies as :meth:`drive` first finds them in the field.
    The collision handlers are held by this object, so a field that is dropped
    stops hearing the world; :meth:`close` removes the bodies as well.
    """

    def __init__(self, physics: Physics,
                 bounds: tuple[float, float, float, float], *,
                 radius: float = 0.4, mass: float = 5.0,
                 acceleration: float = 8.0, elevation: float = 0.0) -> None:
        if not radius > 0.0:
            raise ValueError('a figure\'s body needs a radius above 0, got %r' % (radius,))
        if not mass > 0.0:
            raise ValueError('a figure\'s body needs a mass above 0, got %r' % (mass,))
        if not acceleration > 0.0:
            raise ValueError('a figure\'s body needs an acceleration above 0, got %r'
                             % (acceleration,))
        self.physics = physics
        x0, x1, z0, z1 = bounds
        self.bounds = (float(x0), float(x1), float(z0), float(z1))
        #: Metres between a figure's centre and the surface of its body.
        self.radius = float(radius)
        self.mass = float(mass)
        #: The most a figure's velocity changes by in a second, m/s a second.
        self.acceleration = float(acceleration)
        self.elevation = float(elevation)
        #: The figures' bodies, a row for each figure of the field.
        self.bodies: list[Body] = []
        self.walls: list[Body] = self._enclose()
        self._rows: dict[int, int] = {}
        self._pushes: dict[int, np.ndarray] = {}
        self._velocity = np.zeros((0, 2), dtype='d')
        self._handlers = [physics.addEventHandler(name, function=self._touched)
                          for name in ('hit', 'touching')]
        #: How many times a figure has been turned away from what it walked into.
        self.turned = 0

    def __len__(self) -> int:
        return len(self.bodies)

    # -- the world ---------------------------------------------------------
    def _enclose(self) -> list[Body]:
        """Four static boxes along the edges of the field, as far out as a body is wide."""
        x0, x1, z0, z1 = self.bounds
        edge = self.radius + WALL / 2.0
        height = self.elevation + self.radius
        across, along = x1 - x0 + 2.0 * (self.radius + WALL), z1 - z0 + 2.0 * (self.radius + WALL)
        walls = []
        for centre, size in (((x0 - edge, z0 + (z1 - z0) / 2.0), (WALL, 2.0, along)),
                             ((x1 + edge, z0 + (z1 - z0) / 2.0), (WALL, 2.0, along)),
                             ((x0 + (x1 - x0) / 2.0, z0 - edge), (across, 2.0, WALL)),
                             ((x0 + (x1 - x0) / 2.0, z1 + edge), (across, 2.0, WALL))):
            walls.append(self.physics.add_static(
                None, proxy=Proxy.box(size), translation=(centre[0], height, centre[1])))
        return walls

    def _admit(self, wander: Wander) -> None:
        """Give a body to each figure of ``wander`` that has none yet."""
        for row in range(len(self.bodies), len(wander.state)):
            x, z = wander.position[row]
            body = self.physics.add_dynamic(
                None, proxy=Proxy.sphere(self.radius), mass=self.mass,
                translation=(float(x), self.elevation + self.radius, float(z)),
                friction=0.0, restitution=0.0, linear_damping=0.0, gravity_factor=0.0)
            self.bodies.append(body)
            self._rows[body.uid] = row
        grown = len(self.bodies) - len(self._velocity)
        if grown:
            self._velocity = np.concatenate([self._velocity, np.zeros((grown, 2))])

    # -- contacts ----------------------------------------------------------
    def _touched(self, collision: Collision) -> None:
        """Add the push of one contact to each figure of the pair that is one of ours."""
        normal = np.asarray(collision.normal, dtype='d')[[0, 2]]
        for side, sign in ((collision.body, 1.0), (collision.other, -1.0)):
            row = None if side is None else self._rows.get(side.uid)
            if row is not None:
                self._pushes[row] = self._pushes.get(row, 0.0) + sign * normal

    # -- the frame ---------------------------------------------------------
    def collect(self, wander: Wander) -> None:
        """Read the world back into ``wander``, and turn the figures that walked into another.

        Every figure with a body is placed where the world has put it: pushed
        aside by a figure that met it, or held clear of a wall. Then each
        figure that a contact pushed, and that was walking into what pushed
        it, is turned to face along the push. A figure that was pushed from
        behind, or that was standing, is not turned.
        """
        count = len(self.bodies)
        if count:
            poses = self.physics.poses(self.bodies)
            position = wander.position.copy()
            position[:count] = poses.position[:, [0, 2]]
            wander.settle(position)
            self._velocity = poses.velocity[:, [0, 2]].copy()
        pushes, self._pushes = self._pushes, {}
        rows = np.asarray([row for row, push in pushes.items()
                           if float(np.hypot(*push)) > MINIMUM_PUSH], dtype=np.intp)
        if not len(rows):
            return
        push = np.asarray([pushes[row] for row in rows.tolist()], dtype='d')
        push /= np.hypot(push[:, 0], push[:, 1])[:, None]
        ahead = np.stack([np.sin(wander.heading[rows]), np.cos(wander.heading[rows])], axis=1)
        into = np.einsum('ij,ij->i', ahead, push) < 0.0
        rows, push, ahead = rows[into], push[into], ahead[into]
        away = _sidestep(ahead, push)
        self.turned += wander.redirect(rows, np.arctan2(away[:, 0], away[:, 1]))

    def drive(self, wander: Wander, dt: float) -> None:
        """Steer each figure's body towards the velocity its heading and walk weight ask for.

        A body's velocity changes by at most :attr:`acceleration` times ``dt``
        from the one the world reports for it. Writing the asked-for velocity
        outright would put a figure back into the contact the world had just
        pushed it out of, with its full walking speed, once a frame; a figure
        ringed by others would then be driven into them harder than the world
        can push it back. Bounded, the push into them is a fraction of a
        step's correction. A body the world reports at the velocity asked for
        is not written, so a figure walking straight on costs the world no
        command.
        """
        self._admit(wander)
        wanted = wander.velocity()[:len(self.bodies)]
        reach = self.acceleration * max(0.0, float(dt))
        step = wanted - self._velocity
        length = np.hypot(step[:, 0], step[:, 1])
        step *= np.minimum(1.0, reach / np.maximum(length, 1e-12))[:, None]
        changed = np.flatnonzero(length > VELOCITY_TOLERANCE)
        if not len(changed):
            return
        target = self._velocity[changed] + step[changed]
        velocity = np.zeros((len(changed), 3))
        velocity[:, [0, 2]] = target
        self.physics.set_velocities([self.bodies[row] for row in changed.tolist()], velocity)
        self._velocity[changed] = target

    def close(self) -> None:
        """Stop hearing the world and remove every body this made."""
        for handler in self._handlers:
            if handler is not None:
                handler.cancel()
        self._handlers = []
        for body in (*self.bodies, *self.walls):
            if body.alive:
                body.remove()
        self.bodies, self.walls, self._rows, self._pushes = [], [], {}, {}
        self._velocity = np.zeros((0, 2), dtype='d')


def _sidestep(ahead: np.ndarray, push: np.ndarray) -> np.ndarray:
    """Directions leading round what each figure walked into and away from it.

    ``ahead`` and ``push`` are unit ``(N, 2)`` vectors: where each figure was
    going, and the way the contact pushed it. The way round is the part of
    ``ahead`` along the contact's surface, which is the shortest turn that
    stops it walking into the other figure, with ``push`` added so it also
    leaves. A figure walking straight into the other has no such part and goes
    to its left, where ``left`` is turned a quarter circle from ``push``.
    """
    along = ahead - np.einsum('ij,ij->i', ahead, push)[:, None] * push
    length = np.hypot(along[:, 0], along[:, 1])
    left = np.stack([-push[:, 1], push[:, 0]], axis=1)
    along = np.where((length < HEAD_ON)[:, None], left,
                     along / np.maximum(length, HEAD_ON)[:, None])
    return np.asarray(along + OUTWARD * push)
