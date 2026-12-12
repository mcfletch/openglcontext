"""Shapes the Vulkan pass holds in its pooled store of static meshes.

The pass pools a ``PBRMesh`` that is ``static`` and ``unique``: the mesh never changes, and
nothing else repeats it, so the pass keys it by node and does not hash its arrays.
"""
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['static_shape']


def static_shape(geometry: Geometry, material: basenodes.PhysicalMaterial) -> basenodes.Shape:
    """A ``Shape`` of ``geometry`` in ``material`` that the pass pools, at the origin of its parent."""
    look = basenodes.Appearance(material=material)
    mesh = PBRMesh(positions=geometry.positions, normals=geometry.normals, texcoords=geometry.texcoords,
                   tangents=geometry.tangents, indices=geometry.indices, appearance=look, unique=True)
    mesh.static = True
    return basenodes.Shape(geometry=mesh, appearance=look)
