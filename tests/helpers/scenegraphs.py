"""Walks of a loaded or built scenegraph, over ``children``."""
from typing import Any

from OpenGLContext.scenegraph.shape import Shape


def nodes_in(node: Any) -> list[Any]:
    """``node`` and every node below it, a parent before its children."""
    found = [node]
    for child in getattr(node, 'children', None) or []:
        found.extend(nodes_in(child))
    return found


def shapes_in(node: Any) -> list[Any]:
    """The ``Shape`` nodes of ``node`` and below it, in :func:`nodes_in`'s order."""
    return [found for found in nodes_in(node) if isinstance(found, Shape)]


def first_with_geometry(node: Any) -> Any:
    """The first node below ``node`` that has a geometry, or ``None``."""
    return next((found for found in nodes_in(node)[1:]
                 if getattr(found, 'geometry', None) is not None), None)
