"""Scenegraph node"""
from typing import Any

from vrml.vrml97 import scenegraph, nodetypes
from vrml import field, node
from vrml.x3d import scene as x3dscene
from OpenGLContext.events import systemtime
from OpenGLContext.scenegraph.grouping import typed_children

class SceneGraph(scenegraph.SceneGraph):
    """SceneGraph node, the root of a scenegraph hierarchy

    See:
        vrml.vrml97.scenegraph.SceneGraph for
        implementation details

    The scene's time is the engine's (:meth:`clock`), which the X3D nodes
    rooted in it stamp with (:mod:`vrml.x3d.timing`).
    """
    boundViewpoint = node.SFNode( 'boundViewpoint' )
    viewpointPaths = ()
    def clock(self) -> float:
        """The engine's time, in seconds"""
        return systemtime.systemTime()
    def renderedChildren(
        self, types: Any = (nodetypes.Children, nodetypes.Rendering,)
    ) -> list[Any]:
        """The children that are instances of ``types``, kept until ``children`` changes"""
        return typed_children(self, type(self).children, types)



class X3DScene(SceneGraph, x3dscene.X3DScene):
    """An X3D document's scene, drawn as any `SceneGraph` is

    The document's profile, version, components, units, metadata and the
    problems reading it found are fields of `vrml.x3d.scene.X3DScene`.
    """
    PROTO = 'X3DScene'
