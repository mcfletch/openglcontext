"""Nodes being made that no scene holds yet

The passes count changes of what they draw from messages that every node sends: a child added to any node has the Vulkan
pass walk its scene again, and a geometry or an appearance set on any shape has it look for the mirrors again.  A thread
that makes a model to be drawn later sends those messages for nodes no scene holds.  Inside :func:`building` they are not
counted::

    with unattached.building():
        scene = load_gltf(data)

The block holds for the thread that entered it.  Adding what was made to a scene, after the block, is a change like any
other.  Nothing that a scene already holds may be changed inside the block.
"""
from __future__ import annotations

import contextlib
import threading
from collections.abc import Iterator

__all__ = ['building', 'is_building']

_local = threading.local()


@contextlib.contextmanager
def building() -> Iterator[None]:
    """A block that makes nodes no scene holds: the messages this thread sends in it are not counted as changes of a scene."""
    depth = getattr(_local, 'depth', 0)
    _local.depth = depth + 1
    try:
        yield
    finally:
        _local.depth = depth


def is_building() -> bool:
    """Whether this thread is inside :func:`building`."""
    return getattr(_local, 'depth', 0) > 0
