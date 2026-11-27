"""Scenes of a brick wall and a lightmap, for the lightmap tests that draw."""
from __future__ import annotations

import numpy as np
from PIL import Image

from OpenGLContext.passes import lightmapcoding
from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.lightmap import Lightmap
from OpenGLContext.scenegraph.pbrmesh import PBRMesh

#: Texels on a side of the lightmap images in these scenes.
SIDE = 4

#: No environment light and no headlight: what lights the wall is the lightmap.
DARK = {'OPENGLCONTEXT_IBL': 'off'}


def lightmap_images(ambient, direction, directional, side=SIDE):
    """The ambient and direction images (``RGBA``) of one light over every texel."""
    shape = (side, side, 3)
    first, second = lightmapcoding.encode(np.broadcast_to(ambient, shape),
                                          np.broadcast_to(direction, shape),
                                          np.broadcast_to(directional, shape))
    return Image.fromarray(first, 'RGBA'), Image.fromarray(second, 'RGBA')


def directional_lightmap(ambient, direction, directional, **named):
    """A directional :class:`Lightmap` of a uniform light."""
    first, second = lightmap_images(ambient, direction, directional)
    return Lightmap(texture=ImageDataTexture(image=first), directionTexture=ImageDataTexture(image=second), **named)


def irradiance_lightmap(colour, side=SIDE, **named):
    """An irradiance-only :class:`Lightmap` of one colour, linear light."""
    image = np.empty((side, side, 4), np.uint8)
    image[..., :3] = np.clip(np.sqrt(np.asarray(colour, 'd') / lightmapcoding.RANGE) * 255.0 + 0.5, 0, 255)
    image[..., 3] = 255
    return Lightmap(texture=ImageDataTexture(image=Image.fromarray(image, 'RGBA')), **named)


def brick_wall(lightmap, turn=0, size=2.0, relief=3.0):
    """A brick wall facing +z with ``lightmap`` on its material, its normal map turned ``turn`` quarter turns.

    The wall has a second set of texture coordinates covering the lightmap once.
    """
    maps = surfaces.brick(128)
    material = surfaces.pbr_material(maps, relief=relief, metallic=0.0, roughness=1.0)
    if turn:
        normal = material.normalTexture
        normal.image = normal.image.rotate(90 * turn)
    if lightmap is not None:
        material.lightmap = lightmap
    panel = surfaces.panel(size, size, repeat=0.5)
    uv1 = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], 'f')
    appearance = basenodes.Appearance(material=material)
    mesh = PBRMesh(positions=panel.positions, normals=panel.normals, texcoords=panel.texcoords,
                   tangents=panel.tangents, indices=panel.indices, texcoords1=uv1, appearance=appearance)
    return [basenodes.NavigationInfo(headlight=False, type=['NONE']),
            basenodes.Viewpoint(position=(0.0, 0.0, 3.0)),
            basenodes.Shape(geometry=mesh, appearance=appearance)]
