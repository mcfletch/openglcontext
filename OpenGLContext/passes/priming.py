"""Making what a frame asks of a subtree before the frame that first draws it

The first frame that draws a shape works out its state (:mod:`~OpenGLContext.passes.shapestate`), the
parts of the lit program it needs, its bounding volume and the matrices of the transforms above it, and a
tile of a streamed world brings thousands of shapes at once. None of that needs a graphics context, so
:func:`prime` makes it from a loader thread, once the subtree is built and before it is mounted in a
scene. The frame that draws the tile then reads what is held.

What is made is held on the nodes, as it is when a frame makes it, and cleared by the same signals, so a
field set between :func:`prime` and the first frame is read as it would have been without it.
"""
from __future__ import annotations

from typing import Any

from vrml.x3d import behaviours

from OpenGLContext.passes import shapestate
from OpenGLContext.scenegraph import boundingvolume
from OpenGLContext.scenegraph.walk import reachable

__all__ = ['prime']

CHILD_FIELDS = ('children',)

#: The matrices of a transform that is made from its own fields alone, which a transform that is posed, faces the view or is moved by physics is not.
_PLAIN_MATRICES = behaviours.LocalMatrices.localMatrices


def prime(root: Any) -> int:
    """Make the state, the needs of the lit program and the bounding volume of every shape under ``root`` and the matrices of every transform, returning the number of shapes

    The nodes are reached through ``children``. A geometry whose volume is made against a render mode, as the
    extent of text is, has none made. Any thread may call it, while no other thread is drawing ``root``.
    """
    from OpenGLContext.passes.shaderfeatures import shape_needs  # noqa: PLC0415 shaderfeatures imports the lit program's parts

    shapes = 0
    measuring = boundingvolume.measuring_mode()
    for node in reachable(root, CHILD_FIELDS):
        if shapestate.has_state(node):
            shapestate.state_of(node)
            shape_needs(node)
            try:
                node.boundingVolume(measuring)
            except Exception:  # noqa: BLE001 a geometry that is measured against a real render mode is measured by the frame
                pass
            shapes += 1
        elif getattr(type(node), 'localMatrices', None) is _PLAIN_MATRICES:
            node.localMatrices()
    return shapes
