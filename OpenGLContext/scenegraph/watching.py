"""Which nodes a cache holder is already connected to -- no GL.

A cache holder (:class:`vrml.cache.CacheHolder`) keeps its dependencies when a
field it watches is set and its value is cleared, so the value that is built
next needs connecting to only the nodes the holder has not met.  Connecting a
node's fields is a dispatcher call for each field and signal; a texture
transform an animation sets every frame would otherwise have them made again
for every draw that reads it.
"""
from __future__ import annotations

import weakref
from typing import Any

__all__ = ['depend', 'depend_all', 'first_watch']

#: The nodes each holder has been connected to, by the part of the node watched,
#: held weakly on both sides.
_WATCHED: "weakref.WeakKeyDictionary[Any, dict[str, weakref.WeakSet[Any]]]" = weakref.WeakKeyDictionary()


def first_watch(holder: Any, source: Any, part: str = '') -> bool:
    """True the first time ``holder`` is given ``source`` to watch, and False after

    ``part`` names what of the node is watched, where a holder watches a node
    in more than one way: its fields, or one field.
    """
    parts = _WATCHED.get(holder)
    if parts is None:
        parts = _WATCHED[holder] = {}
    watched = parts.get(part)
    if watched is None:
        watched = parts[part] = weakref.WeakSet()
    if source in watched:
        return False
    watched.add(source)
    return True


def depend(holder: Any, node: Any, field: Any) -> None:
    """Make ``holder`` clear when ``field`` of ``node`` is set, deleted or routed to

    Every holder that watches a node shares the node's one connection to the dispatcher
    (:func:`OpenGLContext.passes.shapestate.depend_on_field`), where :meth:`vrml.cache.CacheHolder.depend`
    makes three of its own for each field: a scene of hundreds of materials, each with a holder for its mapping and one for its layers,
    made tens of thousands of them.
    """
    from OpenGLContext.passes import shapestate  # noqa: PLC0415 the passes import the scenegraph, so this is read when first asked

    shapestate.depend_on_field(holder, node, field)


def depend_all(holder: Any, node: Any) -> None:
    """Make ``holder`` clear when any field of ``node``, or of a node its fields hold, is set

    One subscription to the node's watch (:func:`OpenGLContext.passes.shapestate.watch`) in place of one for each of its fields,
    for a holder whose value is made from the whole of the node.
    """
    from OpenGLContext.passes import shapestate  # noqa: PLC0415 the passes import the scenegraph, so this is read when first asked

    shapestate.watch(holder, node)
