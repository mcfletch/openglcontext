"""Material maps."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import lit, sun


def picture_texture(rows, **fields):
    """An ImageDataTexture of ``rows``, an ``(h, w, 3)`` or ``(h, w, 4)`` uint8 array, top row first."""
    import numpy as np
    from PIL import Image

    from OpenGLContext.scenegraph.imagedata import ImageDataTexture

    return ImageDataTexture(image=Image.fromarray(np.asarray(rows, dtype=np.uint8)), **fields)


def grid(size):
    import numpy as np

    return np.mgrid[0:size, 0:size]


def weave(size=16, **fields):
    """Base colour: a coloured checker whose cells shade from red to green."""
    import numpy as np

    y, x = grid(size)
    rows = np.zeros((size, size, 3), np.uint8)
    cell = ((x // 4 + y // 4) % 2) == 0
    rows[..., 0] = np.where(cell, 230, 40)
    rows[..., 1] = (x * 255 // (size - 1)).astype(np.uint8)
    rows[..., 2] = np.where(cell, 60, 200)
    return picture_texture(rows, **fields)


def roughness_and_metal(size=16, **fields):
    """Metallic-roughness: roughness in green runs down the rows, metal in blue is a checker."""
    import numpy as np

    y, x = grid(size)
    rows = np.zeros((size, size, 3), np.uint8)
    rows[..., 1] = 40 + (y * 215 // (size - 1))
    rows[..., 2] = np.where(((x // 4 + y // 4) % 2) == 0, 255, 0)
    return picture_texture(rows, **fields)


def bumps(size=16, **fields):
    """A tangent-space normal map of square cells that lean left and right."""
    import numpy as np

    y, x = grid(size)
    lean = np.where(((x // 4 + y // 4) % 2) == 0, 0.7, -0.7)
    rows = np.zeros((size, size, 3), np.uint8)
    rows[..., 0] = (lean * 0.5 + 0.5) * 255
    rows[..., 1] = 128 + (np.where(x % 4 < 2, 25, -25))
    rows[..., 2] = (np.sqrt(1.0 - lean ** 2) * 0.5 + 0.5) * 255
    return picture_texture(rows, **fields)


def shade_map(size=16, **fields):
    """An occlusion map: dark squares on a light field, in the red channel."""
    import numpy as np

    y, x = grid(size)
    rows = np.full((size, size, 3), 255, np.uint8)
    rows[..., 0] = np.where(((x // 4 + y // 4) % 2) == 0, 40, 255)
    return picture_texture(rows, **fields)


def glow_map(size=16, **fields):
    """An emissive map: coloured spots on black."""
    import numpy as np

    y, x = grid(size)
    rows = np.zeros((size, size, 3), np.uint8)
    spot = ((x % 8) - 4) ** 2 + ((y % 8) - 4) ** 2 < 6
    rows[..., 0] = np.where(spot, 255, 0)
    rows[..., 1] = np.where(spot, 140, 0)
    rows[..., 2] = np.where(spot & (x > 7), 255, 0)
    return picture_texture(rows, **fields)


def noise_map(size=64, **fields):
    """Fine detail that mip levels average: noise of a fixed seed."""
    import numpy as np

    random = np.random.default_rng(7)
    return picture_texture(random.integers(0, 256, (size, size, 3)), **fields)


def mapped(geometry=None, appearance_fields=None, colour=(0.9, 0.9, 0.9), **fields):
    """A shape whose PhysicalMaterial has the given fields, on a sphere unless ``geometry`` says."""
    material = basenodes.PhysicalMaterial(baseColor=colour, **fields)
    appearance = basenodes.Appearance(material=material, **(appearance_fields or {}))
    return basenodes.Shape(appearance=appearance, geometry=geometry or basenodes.Sphere(radius=1.8))


def mapped_scene(**fields):
    return [sun(), mapped(**fields)]


def base_colour_map():
    return mapped_scene(baseTexture=weave())


def roughness_metal_map():
    return mapped_scene(baseTexture=weave(), metallicRoughnessTexture=roughness_and_metal(), metallic=1.0)


def normal_mapped_sphere():
    return mapped_scene(normalTexture=bumps())


def normal_mapped_mesh_with_no_tangents():
    """A PBRMesh of a tilted quad with a normal map and no tangents: both APIs draw it without the map."""
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh

    positions = np.array([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], 'f')
    normals = np.tile(np.array([0, 0, 1], 'f'), (4, 1))
    texcoords = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f')
    mesh = PBRMesh(positions=positions, normals=normals, texcoords=texcoords, indices=np.array([0, 1, 2, 0, 2, 3], 'uint32'), solid=False)
    material = basenodes.PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), normalTexture=bumps(), roughness=0.4)
    quad = basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=mesh)
    return [sun(), basenodes.Transform(rotation=(0, 1, 0, 0.5), children=[quad])]


def normal_mapped_box():
    return [sun(), mapped(basenodes.Box(size=(2.5, 2.5, 2.5)), normalTexture=bumps(), normalScale=1.5)]


def occlusion_mapped():
    return mapped_scene(baseTexture=weave(), occlusionTexture=shade_map(), occlusionStrength=0.8)


def emissive_mapped():
    return mapped_scene(colour=(0.3, 0.3, 0.3), emissiveTexture=glow_map(), emissiveColor=(1.0, 1.0, 1.0),
                        emissiveStrength=2.0)


def every_map():
    return [sun(), basenodes.PointLight(location=(2, 2, 3), intensity=1.0, color=(0.4, 0.5, 1.0)),
            mapped(baseTexture=weave(), metallicRoughnessTexture=roughness_and_metal(),
                   normalTexture=bumps(), occlusionTexture=shade_map(), emissiveTexture=glow_map(),
                   emissiveColor=(0.6, 0.6, 0.6), metallic=0.8, roughness=0.7)]


def transformed_map():
    transform = basenodes.TextureTransform(scale=(2.0, 3.0), rotation=0.4, translation=(0.2, 0.1))
    return [sun(), mapped(appearance_fields={'textureTransform': transform}, baseTexture=weave())]


def transformed_texture_of_an_appearance():
    """A VRML97 appearance: its texture and its texture transform beside a Material."""
    texture = basenodes.PixelTexture(
        image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    appearance = basenodes.Appearance(
        material=basenodes.Material(), texture=texture,
        textureTransform=basenodes.TextureTransform(scale=(3.0, 3.0), center=(0.5, 0.5), rotation=0.6))
    return [sun(), basenodes.Shape(appearance=appearance, geometry=basenodes.Sphere(radius=1.8))]


def two_transforms_by_label():
    """Base colour and emissive maps each read through a transform of their own."""
    from vrml.x3d import nodes as x3d

    transforms = x3d.MultiTextureTransform(textureTransform=[
        basenodes.TextureTransform(scale=(2.0, 2.0), mapping='base'),
        basenodes.TextureTransform(rotation=0.8, translation=(0.3, 0.0), mapping='glow')])
    return [sun(), mapped(appearance_fields={'textureTransform': transforms}, baseTexture=weave(),
                          baseTextureMapping='base', emissiveTexture=glow_map(),
                          emissiveTextureMapping='glow', emissiveColor=(1.0, 1.0, 1.0))]


def second_coordinate_set():
    """A quad whose second texture coordinate set mirrors the first; the base map reads the second."""
    from vrml.x3d import nodes as x3d

    first = [(0, 0), (1, 0), (1, 1), (0, 1)]
    second = [(1, 0), (0, 0), (0, 1), (1, 1)]
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=x3d.MultiTextureCoordinate(texCoord=[
            basenodes.TextureCoordinate(point=first), basenodes.TextureCoordinate(point=second)]))
    return [sun(), mapped(face, baseTexture=weave(), baseTextureMapping='TEXCOORD_1')]


def stretched_quad(repeat, **fields):
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(-0.5, -0.5), (1.5, -0.5), (1.5, 1.5), (-0.5, 1.5)]))
    return [sun(), mapped(face, baseTexture=weave(repeatS=repeat, repeatT=repeat))]


def repeated_map():
    return stretched_quad(True)


def clamped_map():
    return stretched_quad(False)


def minified_map():
    """Noise at four texels to the pixel, which only the mip levels average."""
    return [sun(), mapped(basenodes.Box(size=(2.5, 2.5, 2.5)), baseTexture=noise_map(128))]


def cutout_map(size=16, **fields):
    """Colour with an alpha that is 255, 150 or 0 in cells: a hard cutout and a part-transparent one."""
    import numpy as np

    y, x = grid(size)
    cells = (x // 4 + y // 4) % 3
    rows = np.zeros((size, size, 4), np.uint8)
    rows[..., 0] = 60 + x * 12
    rows[..., 1] = 220 - y * 10
    rows[..., 2] = 90
    rows[..., 3] = np.choose(cells, [255, 150, 0])
    return picture_texture(rows, **fields)


def cutout_over_a_box(appearance_fields=None, **fields):
    """A quad wearing the cutout, in front of a box that shows through where it has no pixels."""
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 1), (2, -2, 1), (2, 2, 1), (-2, 2, 1)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (1, 0), (1, 1), (0, 1)]))
    behind = basenodes.Transform(translation=(0, 0, -1), children=[
        lit(basenodes.Box(size=(3, 3, 1)), (0.9, 0.8, 0.2))])
    return [sun(), behind, mapped(face, appearance_fields, baseTexture=cutout_map(), **fields)]


def alpha_mask():
    return cutout_over_a_box({'alphaMode': 'MASK', 'alphaCutoff': 0.5})


def alpha_mask_of_a_higher_cutoff():
    return cutout_over_a_box({'alphaMode': 'MASK', 'alphaCutoff': 0.8})


def alpha_blend():
    return cutout_over_a_box()


def alpha_opaque():
    return cutout_over_a_box({'alphaMode': 'OPAQUE'}, transparency=0.4)
