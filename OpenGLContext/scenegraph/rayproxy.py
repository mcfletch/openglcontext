"""Geometry that rays meet and the frame does not draw: the stand-in a ray scene holds for shapes that are drawn at several levels of detail.  No GL.

A frame that traces shadows, reflections, occlusion or bounce light places every shape it draws in the ray scene.  A building drawn at a level
of detail chosen from the camera is then in the ray scene at that level, and the scene changes whenever a level does.  :class:`RayProxy` holds
the shapes the rays meet instead: it draws nothing, and a pass with ray queries places the shapes under it (with their materials) in its ray scene
whatever the camera does.  The drawn shapes say they are not in the ray scene with ``Shape.visibleToRays`` false, and that the proxy casts their traced
shadow with ``Shape.shadowByProxy`` true, which leaves them out of the shadow maps of a frame whose shadows are traced.

A render pass without ray queries has nothing to place, and the node contributes nothing to its frame, its shadow maps or the bounds of the scene.
"""
from __future__ import annotations

from typing import Any

from OpenGLContext.scenegraph import boundingvolume, group

__all__ = ['RayProxy']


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
