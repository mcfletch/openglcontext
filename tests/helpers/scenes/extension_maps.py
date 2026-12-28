"""Material extensions: maps."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, sun
from tests.helpers.scenes.extension_factors import lamps
from tests.helpers.scenes.instancing import ring, tint
from tests.helpers.scenes.material_maps import bumps, grid, mapped, picture_texture, weave
from tests.helpers.scenes.transmission import glass, stripes


def extension_map(red=None, green=None, blue=None, alpha=None, size=16, **fields):
    """A map of four channels, each ``'x'`` or ``'y'`` (a ramp along the columns or the rows), ``'checker'``,
    ``'spots'`` or a level from 0 to 1; a channel left out is full."""
    import numpy as np

    y, x = grid(size)
    rows = np.full((size, size, 4), 255, np.uint8)
    for index, kind in enumerate((red, green, blue, alpha)):
        if kind is None:
            continue
        if kind == 'x':
            values = 30 + x * 225 // (size - 1)
        elif kind == 'y':
            values = 30 + y * 225 // (size - 1)
        elif kind == 'checker':
            values = np.where(((x // 4 + y // 4) % 2) == 0, 255, 20)
        elif kind == 'spots':
            values = np.where(((x % 8) - 4) ** 2 + ((y % 8) - 4) ** 2 < 8, 255, 40)
        else:
            values = np.full((size, size), int(kind * 255))
        rows[..., index] = values
    return picture_texture(rows, **fields)


def coat_map():
    return lamps(colour=(0.6, 0.1, 0.1), roughness=0.6, clearcoat=1.0, clearcoatRoughness=0.05,
                 clearcoatTexture=extension_map(red='checker'))


def coat_roughness_map():
    return lamps(colour=(0.1, 0.3, 0.6), roughness=0.6, clearcoat=1.0, clearcoatRoughness=1.0,
                 clearcoatRoughnessTexture=extension_map(green='y', alpha=0.2))


def coat_normal_map():
    return lamps(colour=(0.5, 0.5, 0.1), roughness=0.7, clearcoat=1.0, clearcoatRoughness=0.1,
                 clearcoatNormalTexture=bumps(), clearcoatNormalScale=1.5)


def coat_with_base_normal_map():
    return lamps(colour=(0.5, 0.5, 0.1), roughness=0.7, clearcoat=1.0, clearcoatRoughness=0.1,
                 normalTexture=bumps(), clearcoatTexture=extension_map(red='x'))


def sheen_maps():
    return lamps(colour=(0.1, 0.1, 0.3), roughness=0.8, sheenColor=(1.0, 1.0, 1.0), sheenRoughness=1.0,
                 sheenColorTexture=weave(), sheenRoughnessTexture=extension_map(alpha='y'))


def specular_maps():
    return lamps(colour=(0.5, 0.2, 0.2), roughness=0.25, ior=2.0, specular=1.0, specularColor=(1.0, 1.0, 1.0),
                 specularTexture=extension_map(alpha='checker'), specularColorTexture=weave())


def iridescence_maps():
    return lamps(colour=(0.5, 0.5, 0.5), roughness=0.15, iridescence=1.0, iridescenceThicknessMin=100.0,
                 iridescenceThicknessMax=600.0, iridescenceTexture=extension_map(red='spots'),
                 iridescenceThicknessTexture=extension_map(green='x'))


def anisotropy_map():
    return lamps(colour=(0.9, 0.8, 0.7), metallic=1.0, roughness=0.4, anisotropyStrength=1.0,
                 anisotropyTexture=extension_map(red='x', green='y', blue='checker'))


def diffuse_transmission_maps():
    return [basenodes.DirectionalLight(direction=(0.3, -0.2, -1), intensity=2.0),
            mapped(colour=(0.9, 0.9, 0.9), metallic=0.0, roughness=0.8, diffuseTransmission=1.0,
                   diffuseTransmissionColor=(1.0, 1.0, 1.0), diffuseTransmissionTexture=extension_map(alpha='checker'),
                   diffuseTransmissionColorTexture=weave())]


def transmission_maps():
    return [*stripes(), glass(radius=1.3, transmissionTexture=extension_map(red='checker'),
                              thicknessTexture=extension_map(green='x'))]


def maps_of_two_sizes():
    return lamps(colour=(0.6, 0.1, 0.1), roughness=0.5, clearcoat=1.0, clearcoatRoughness=0.1,
                 sheenColor=(0.8, 0.8, 0.2), sheenRoughness=0.5,
                 clearcoatTexture=extension_map(red='checker', size=8),
                 sheenRoughnessTexture=extension_map(alpha='y', size=32))


def maps_through_a_transform():
    transform = basenodes.TextureTransform(scale=(2.0, 2.0), rotation=0.3, translation=(0.1, 0.0))
    return [sun(), mapped(appearance_fields={'textureTransform': transform}, colour=(0.6, 0.1, 0.1), metallic=0.0,
                          roughness=0.5, clearcoat=1.0, clearcoatRoughness=0.05,
                          clearcoatTexture=extension_map(red='checker'))]


def maps_of_a_second_coordinate_set():
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (0, 0), (0, 0), (0, 0)]))
    return [sun(), mapped(face, colour=(0.6, 0.1, 0.1), metallic=0.0, roughness=0.5, clearcoat=1.0,
                          clearcoatRoughness=0.05, clearcoatTexture=extension_map(red='x'))]


EXTENSION_MAP_SCENES = {
    'clearcoat map': coat_map,
    'clearcoat roughness map': coat_roughness_map,
    'clearcoat normal map': coat_normal_map,
    'clearcoat over a normal map': coat_with_base_normal_map,
    'sheen maps': sheen_maps,
    'specular maps': specular_maps,
    'iridescence maps': iridescence_maps,
    'anisotropy map': anisotropy_map,
    'diffuse transmission maps': diffuse_transmission_maps,
    'transmission and thickness maps': transmission_maps,
    'extension maps of two sizes': maps_of_two_sizes,
    'extension maps through a texture transform': maps_through_a_transform,
}
DEFINITIONS['transmission and thickness maps'] = {'transmission': 'full'}
SCENES.update(EXTENSION_MAP_SCENES)


def coated_spheres():
    """Twelve spheres of one clearcoated material, each a colour of its own, which batch with the coat they share."""
    def make(index):
        return mapped(basenodes.Sphere(radius=0.6), colour=tint(index, 12), metallic=0.0, roughness=0.5,
                      clearcoat=1.0, clearcoatRoughness=0.1)

    return [sun()] + ring(12, 2.6, make)


def spheres_of_different_coats():
    """Twelve spheres whose clearcoat grows from none to full: each coat is a group of its own."""
    def make(index):
        return mapped(basenodes.Sphere(radius=0.6), colour=(0.7, 0.2, 0.2), metallic=0.0, roughness=0.5,
                      clearcoat=index / 11.0, clearcoatRoughness=0.1)

    return [sun()] + ring(12, 2.6, make)


EXTENSION_INSTANCE_SCENES = {
    'clearcoated spheres in one group': coated_spheres,
    'spheres of different coats': spheres_of_different_coats,
}
SCENES.update(EXTENSION_INSTANCE_SCENES)
