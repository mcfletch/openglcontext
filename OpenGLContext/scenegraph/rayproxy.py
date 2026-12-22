"""Geometry that rays meet and the frame does not draw: the stand-in a ray scene holds for shapes that are drawn at several levels of detail.  No GL.

A frame that traces shadows, reflections, occlusion or bounce light places every shape it draws in the ray scene.  A building drawn at a level
of detail chosen from the camera is then in the ray scene at that level, and the scene changes whenever a level does.  :class:`RayProxy` holds
the shapes the rays meet instead: it draws nothing, and a pass with ray queries places the shapes under it (with their materials) in its ray scene
whatever the camera does.  The drawn shapes say they are not in the ray scene with ``Shape.visibleToRays`` false, and that the proxy casts their traced
shadow with ``Shape.shadowByProxy`` true, which leaves them out of the shadow maps of a frame whose shadows are traced.

A render pass without ray queries has nothing to place, and the node contributes nothing to its frame, its shadow maps or the bounds of the scene.
"""
from __future__ import annotations

import operator
from collections.abc import Sequence
from typing import Any, Optional

from vrml import cache, field

from OpenGLContext.scenegraph import boundingvolume, group

__all__ = ['ProxyShapes', 'RayProxy']


class RayProxy(group.Group):
    """A group of shapes that are in the ray scene and not in the frame.

    The shapes keep their own materials: a ray that meets one shades it with that material, and a shape that casts a shadow (``castShadow``)
    casts it for traced shadows.  Transforms between the proxy and its shapes place them as they do under a ``Group``.
    """

    PROTO = 'RayProxy'

    def renderedChildren(self, types: Any = ()) -> list[Any]:
        """No children: nothing under the node is drawn."""
        return []

    def boundingVolume(self, mode: Any) -> Any:
        """An empty volume, since nothing under the node is in the frame."""
        current = boundingvolume.getCachedVolume(self)
        if current is not None:
            return current
        return boundingvolume.cacheVolume(self, boundingvolume.BoundingBox.union([], None), [(self, 'children')])


class ProxyShapes:
    """The shapes under the ``RayProxy`` nodes at a set of paths, each with its path.

    A pass asks every frame.  The same list comes back, with the same paths, so that each path's matrix stays cached, until the children
    of a group below a proxy or the geometry of a shape there is set, or the paths asked about are others.
    """

    #: How many sets of paths are held at once: a frame asks about one for each of its layers that has proxies.
    HELD = 4

    def __init__(self) -> None:
        self._cache = cache.Cache()

    def of(self, paths: Sequence[Any]) -> list[tuple[Any, Any]]:
        """``(shape, path)`` of each shape under the proxies at ``paths``: a proxy's own children and those of the grouping nodes between."""
        key = tuple(map(id, paths))  # noqa: OGC131 the entry holds the paths and compares them by identity
        held: Optional[tuple[tuple[Any, ...], list[tuple[Any, Any]]]] = self._cache.getData(self, key)
        if held is not None and all(map(operator.is_, paths, held[0])):
            return held[1]
        found: list[tuple[Any, Any]] = []
        watched: list[tuple[Any, str]] = []
        followed = all([_under(path, found, watched) for path in paths])
        entries = self._cache.get(id(self))  # noqa: OGC131 the cache's own key for this object
        if entries is not None and len(entries) >= self.HELD:
            self._cache.clear()
        # A node that answers its children or geometry from something other than a field sends no signal when it changes.
        if followed:
            holder = self._cache.holder(self, (tuple(paths), found), key)
            for node, name in watched:
                holder.depend(node, name)
        return found


def _under(path: Any, found: list[tuple[Any, Any]], watched: list[tuple[Any, str]]) -> bool:
    """Add the shapes below the group at ``path`` to ``found`` and the fields they were found through to ``watched``; False where one of
    those is not a field."""
    node = path[-1]
    if not hasattr(node, 'children'):
        return True
    followed = _watch(node, 'children', watched)
    for child in node.children:
        here = path + child
        if hasattr(child, 'geometry'):
            followed = _watch(child, 'geometry', watched) and followed
        if getattr(child, 'geometry', None):
            found.append((child, here))
        elif hasattr(child, 'children'):
            followed = _under(here, found, watched) and followed
    return followed


def _watch(node: Any, name: str, watched: list[tuple[Any, str]]) -> bool:
    """Add ``name`` of ``node`` to ``watched`` where it is a field."""
    if not isinstance(getattr(type(node), name, None), field.Field):
        return False
    watched.append((node, name))
    return True
