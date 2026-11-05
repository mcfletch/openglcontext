"""Collider sources: bodies that come and go with a point of interest.

Ground chunks near a car, road sections, props, tunnel tiles: a world too large
to hold at once makes its colliders as the focus nears them and drops them as it
leaves. A source is any object with ``update(focus)`` returning a :class:`Changes`::

    class Tiles:
        def update(self, focus):
            return Changes(add=[(key, proxy, position, orientation), ...],
                           remove=[key, ...])

``key`` is anything hashable that names a collider to the source. The service
calls ``update`` once a frame with the position of the focus, makes a static body
for each addition and removes the body of each key in ``remove``. A source
returns only what changed. A source with a ``clear()`` method has it called when
its handle is removed, so it forgets what it made and adds it afresh if it is
added to a service again.

The engine's own sources are the ground of a height field
(:class:`~OpenGLContext.physics.heightfield.HeightFieldColliders`), a road
(:class:`~OpenGLContext.physics.road.RoadColliders`), a world's props
(:class:`~OpenGLContext.physics.props.PropSource`) and the rocks and posts of a
landscape (:class:`~OpenGLContext.physics.landscape.NearbyColliders`).

An addition as a plain tuple is turned by a quaternion ``(x, y, z, w)``, as the
world holds turns. An :class:`Addition` takes either that, as ``orientation=``,
or an axis and an angle in radians, as ``rotation=``, the form ``add_*`` and
``set_transform`` take::

    Addition(key, proxy, position, rotation=(0, 1, 0, math.pi / 2))
"""
from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

from OpenGLContext.physics.checks import vector
from OpenGLContext.physics.poses import vrml_rotation_to_quat

if TYPE_CHECKING:
    from OpenGLContext.physics.body import Body
    from OpenGLContext.physics.proxy import Proxy
    from OpenGLContext.physics.service import Physics

__all__ = ['Addition', 'Changes', 'ColliderSource', 'SourceHandle']


class Addition(NamedTuple):
    """One collider a source adds: its key, shape and position, turned by a quaternion
    ``orientation`` or an axis-angle ``rotation`` (or neither)."""
    key: Hashable
    proxy: Proxy
    position: Sequence[float]
    orientation: Sequence[float] | None = None
    rotation: Sequence[float] | None = None

    def quaternion(self) -> tuple[float, ...] | None:
        """The turn as a quaternion ``(x, y, z, w)``, or None for none.

        Raises ValueError where both ``orientation`` and ``rotation`` are given.
        """
        if self.rotation is not None:
            if self.orientation is not None:
                raise ValueError('an addition is turned by orientation or rotation, not both')
            return tuple(float(v) for v in vrml_rotation_to_quat(vector(self.rotation, 'rotation', 4)))
        return None if self.orientation is None else vector(self.orientation, 'orientation', 4)


@dataclass
class Changes:
    """What a source changed since it was last asked.

    Each addition is an :class:`Addition`, or a tuple ``(key, proxy, position,
    orientation)`` whose ``orientation`` is a quaternion ``(x, y, z, w)`` or None.
    """
    add: Sequence[Addition | tuple[Hashable, Proxy, Sequence[float], Sequence[float] | None]] = field(
        default_factory=list)
    remove: Sequence[Hashable] = field(default_factory=list)


class ColliderSource(Protocol):
    """What the service asks of a source."""

    def update(self, focus: Sequence[float]) -> Changes:
        """The colliders to add and to drop now that the focus is at ``focus``."""
        ...


class SourceHandle:
    """A source added to a service; :meth:`remove` takes it and its bodies out."""

    def __init__(self, physics: Physics, source: Any, focus: Callable[[], Sequence[float]],
                 material: Any = None, collision_filter: int = -1,
                 named: str | None = None) -> None:
        self.physics = physics
        self.source = source
        self.focus = focus
        #: What every body the source makes is given: the material, the index of
        #: the collision filter and the name a strike on the body sounds by.
        self.material = material
        self.collision_filter = collision_filter
        self.named = named
        self.bodies: dict[Hashable, Body] = {}
        self.active = True

    def update(self, focus: Sequence[float] | None = None) -> None:
        """Ask the source what changed at ``focus`` and make it so.

        ``focus`` is where the handle's own focus callable says the focus is,
        where it is left out. The service calls this once a frame; a caller that
        has moved the focus further than a frame does, a teleport, gives the place
        it has moved it to so the colliders there exist before it is seated.
        """
        where = self.focus() if focus is None else focus
        changes = self.source.update(tuple(float(v) for v in where))
        for key in changes.remove:
            body = self.bodies.pop(key, None)
            if body is not None:
                self.physics.remove(body)
        for item in changes.add:
            addition = item if isinstance(item, Addition) else Addition(*item)
            if addition.key not in self.bodies:
                self.bodies[addition.key] = self.physics._add_placed(
                    'static', addition.proxy, addition.position, addition.quaternion(),
                    self.material, self.collision_filter, self.named)

    def remove(self) -> None:
        """Stop asking, remove every body the source made and clear the source where it has
        a ``clear()``. Removing twice is harmless."""
        if not self.active:
            return
        self.active = False
        for body in self.bodies.values():
            self.physics.remove(body)
        self.bodies.clear()
        clear = getattr(self.source, 'clear', None)
        if clear is not None:
            clear()
        if self in self.physics._sources:
            self.physics._sources.remove(self)
