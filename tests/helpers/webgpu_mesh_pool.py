"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_mesh_pool.py``."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from tests.helpers import scenes


def triangle(x, y, size=0.8, unique=True):
    """A static triangle at ``(x, y)``, as a tile loader leaves a mesh; ``unique`` false as a glTF document's is, which a shape of
    equal triangles shares."""
    positions = np.array([(x, y, 0), (x + size, y, 0), (x, y + size, 0)], np.float32)
    mesh = PBRMesh(positions=positions, normals=np.tile((0.0, 0.0, 1.0), (3, 1)).astype(np.float32),
                   texcoords=positions[:, :2], indices=np.array((0, 1, 2), np.uint32), unique=unique)
    mesh.static = True
    return mesh


def field(material_of=None, unique=True):
    """Nine static triangles, each a mesh of its own, drawn with one material unless ``material_of`` names one each."""
    shared = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.3, 0.2), roughness=0.9, metallic=0.0))
    shapes = [basenodes.Shape(geometry=triangle(-3.0 + 2.0 * (n % 3), -3.0 + 2.0 * (n // 3), unique=unique),
                              appearance=shared if material_of is None else material_of(n))
              for n in range(9)]
    return [scenes.sun(), *shapes]
