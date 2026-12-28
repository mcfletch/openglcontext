"""What more than one test module takes from ``tests/unit/gltf/test_gltf_material_pool.py``."""

import numpy as np

from OpenGLContext.loaders.gltf.writer import SceneNode, write_glb
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def _image(colour=(200, 30, 30, 255)):
    from PIL import Image
    return Image.new('RGBA', (4, 4), colour)


def glb(colour=(200, 30, 30, 255), roughness=0.8, hook=None, plain=False):
    material = PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=roughness)
    if not plain:
        material.baseTexture = ImageDataTexture(image=_image(colour))
    if hook is not None:
        material.hook = hook
    mesh = PBRMesh(positions=np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], 'f'), normals=np.array([(0, 0, 1)] * 4, 'f'),
                   indices=np.array([0, 1, 2, 0, 2, 3], np.uint32), appearance=Appearance(material=material))
    return write_glb(SceneNode(mesh=mesh))
