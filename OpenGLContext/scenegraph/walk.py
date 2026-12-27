"""Every node reachable from a root, each once.

A scenegraph may share a subtree between several parents, and a file may
refer back to a node above the one referring to it, so a plain recursive walk
counts a shared node once per parent and does not finish on a cycle.
:func:`reachable` visits each node once, however many ways there are to it,
and uses an explicit stack, so how deep a loaded scene goes is bounded by
memory rather than by the interpreter's recursion limit.

    from OpenGLContext.scenegraph.walk import reachable

    lights = [node for node in reachable(scene) if isinstance(node, Light)]
    meshes = reachable(model, fields=('children', 'geometry'))
"""
from collections.abc import Callable, Iterator, Sequence
from typing import Any

__all__ = ['reachable', 'copy_above']


def reachable(root: Any, fields: Sequence[str] = ('children',)) -> Iterator[Any]:
    """Yield ``root`` and every node reachable from it through ``fields``.

    Depth first, a parent before its children and children in field order,
    each node once. A field may hold one node or a sequence of them; a node
    without the field, or with ``None`` in it, has nothing further there.
    """
    # Each node visited, by address, holding the node so that the address
    # is not handed to another object while the walk is suspended.
    seen: dict[int, Any] = {}
    stack = [root]
    while stack:
        node = stack.pop()
        if id(node) in seen:
            continue
        seen[id(node)] = node
        yield node
        below: list[Any] = []
        for field in fields:
            value = getattr(node, field, None)
            if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
                below.extend(value)
            elif value is not None:
                below.append(value)
        stack.extend(reversed(below))


#: Attributes of a node that belong to the node itself and not to a copy of it.
_OWN = (' root', ' sensitive', 'children')


def copy_above(root: Any, chosen: Callable[[Any], bool]) -> Any:
    """``root`` with copies of the ``chosen`` nodes below it and of every node above them

    A caller changes a field of a chosen copy and leaves the scene it was given
    as it was. Nodes with nothing chosen under them are shared with the
    original, and ``root`` itself is returned where nothing is chosen. A copy
    holds the original's field values, with a ``children`` list of its own.
    Only ``children`` is followed.
    """
    found = list(reachable(root))
    # by address: ``found`` holds every node for as long as the tables do
    copies: dict[int, Any] = {id(node): _copy(node) for node in found if chosen(node)}
    changed = bool(copies)
    while changed:                      # up from the chosen nodes, a level a pass
        changed = False
        for node in reversed(found):
            if id(node) not in copies and any(
                    id(child) in copies for child in getattr(node, 'children', None) or ()):
                copies[id(node)] = _copy(node)
                changed = True
    for node in found:
        children = getattr(node, 'children', None)
        if id(node) in copies and children is not None:
            copies[id(node)].children = [copies.get(id(child), child) for child in children]
    return copies.get(id(root), root)


def _copy(node: Any) -> Any:
    """A new node of ``node``'s class holding its field values"""
    clone = type(node)()
    clone.__dict__.update(
        (name, value) for name, value in node.__dict__.items() if name not in _OWN)
    return clone
