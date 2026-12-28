"""Scenes of a brick wall and a lightmap, for the lightmap tests that draw."""
from __future__ import annotations

import math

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
    """An irradiance-only :class:`Lightmap` of one colour (0 to 1 a channel), linear light, 8 bits."""
    image = np.empty((side, side, 4), np.uint8)
    image[..., :3] = np.clip(np.asarray(colour, 'd') * 255.0 + 0.5, 0, 255)
    image[..., 3] = 255
    return Lightmap(texture=ImageDataTexture(image=Image.fromarray(image, 'RGBA')), **named)


def glb_with_scene_extras(extras, lightmap=None):
    """A glb of one lightmapped wall whose active glTF scene has ``extras``."""
    import json
    import struct

    from OpenGLContext.loaders.gltf.writer import SceneNode, write_glb
    blob = write_glb(SceneNode(mesh=brick_wall(lightmap)[-1].geometry))
    length = struct.unpack_from('<I', blob, 12)[0]
    document = json.loads(blob[20:20 + length])
    document['scenes'][0]['extras'] = extras
    text = json.dumps(document).encode()
    text += b' ' * (-len(text) % 4)
    rest = blob[20 + length:]
    return (blob[:8] + struct.pack('<I', 12 + 8 + len(text) + len(rest)) + struct.pack('<I', len(text)) + blob[16:20]
            + text + rest)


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


def lit_room(lamp=True, size=4.0, height=3.0):
    """A room of brick walls, a wood floor and a plaster ceiling, with a stone table and one lamp.

    Returns ``(children, receivers)``: the scene's nodes and the shapes to bake, each a
    ``Shape`` with a material of its own. The lamp hangs under the ceiling.
    """
    half = size / 2.0
    pi = math.pi
    faces = [
        ('floor', surfaces.panel(size, size, repeat=1.0), surfaces.wood(128), (0, 0, 0), (1, 0, 0, -pi / 2)),
        ('ceiling', surfaces.panel(size, size, repeat=1.0), surfaces.plaster(128), (0, height, 0), (1, 0, 0, pi / 2)),
        ('back', surfaces.panel(size, height, repeat=0.5), surfaces.brick(128), (0, height / 2, -half), (0, 1, 0, 0)),
        ('front', surfaces.panel(size, height, repeat=0.5), surfaces.brick(128), (0, height / 2, half), (0, 1, 0, pi)),
        ('left', surfaces.panel(size, height, repeat=0.5), surfaces.brick(128), (-half, height / 2, 0), (0, 1, 0, pi / 2)),
        ('right', surfaces.panel(size, height, repeat=0.5), surfaces.brick(128), (half, height / 2, 0), (0, 1, 0, -pi / 2)),
        ('table', surfaces.block((1.0, 0.8, 1.0), repeat=0.5), surfaces.sandstone(128), (0.7, 0.4, -0.5), (0, 1, 0, 0)),
    ]
    eye = np.array([-half + 0.7, 1.5, half - 0.3])
    aim = np.array([0.5, 0.8, -0.5]) - eye
    aim /= np.linalg.norm(aim)
    axis = np.cross([0.0, 0.0, -1.0], aim)
    axis /= np.linalg.norm(axis)
    children = [basenodes.NavigationInfo(headlight=False, type=['NONE']),
                basenodes.Viewpoint(position=tuple(eye), orientation=tuple(axis) + (math.acos(-aim[2]),))]
    receivers = []
    for _name, geometry, maps, where, turn in faces:
        material = surfaces.pbr_material(maps, relief=2.0, metallic=0.0, roughness=1.0)
        holder = surfaces.shape(geometry, material, translation=where, rotation=turn)
        children.append(holder)
        receivers.append(holder.children[0])
    if lamp:
        children.append(basenodes.PointLight(location=(0.0, height - 0.3, 0.0), color=(1.0, 0.92, 0.8), intensity=9.0,
                                             attenuation=(1.0, 0.0, 0.08), radius=40.0))
    return children, receivers
