"""Instancing."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import floor, lit, overlooking, sun
from tests.helpers.scenes.material_maps import bumps, mapped, weave


def ring(count, radius, make, centre=(0.0, 0.0, 0.0)):
    """``make(index)`` placed on a circle in the xy plane."""
    import math

    placed = []
    for index in range(count):
        angle = 2.0 * math.pi * index / count
        spot = (centre[0] + radius * math.cos(angle), centre[1] + radius * math.sin(angle), centre[2])
        placed.append(basenodes.Transform(translation=spot, children=[make(index)]))
    return placed


def tint(index, count):
    """A colour for each of ``count`` shapes."""
    import colorsys

    return colorsys.hsv_to_rgb(index / float(count), 0.7, 0.9)


def sphere_field():
    """Twelve spheres of one radius, each its own colour: one geometry, twelve materials."""
    return [sun()] + ring(12, 2.6, lambda i: lit(basenodes.Sphere(radius=0.6), tint(i, 12)))


def mapped_boxes():
    """Eight boxes sharing a base colour map and a normal map, tinted apart."""
    base, normal = weave(), bumps()

    def make(index):
        return mapped(basenodes.Box(size=(0.9, 0.9, 0.9)), colour=tint(index, 8), baseTexture=base,
                      normalTexture=normal)

    turned = [basenodes.Transform(rotation=(0.3, 1.0, 0.2, 0.15 * i), children=[node])
              for i, node in enumerate(ring(8, 2.4, make))]
    return [sun()] + turned


def mirrored_boxes():
    """Eight boxes, every other one mirrored by a negative scale, which turns its triangles about."""
    def make(index):
        scale = (-1.0, 1.0, 1.0) if index % 2 else (1.0, 1.0, 1.0)
        return basenodes.Transform(scale=scale, children=[lit(basenodes.Box(size=(1.0, 1.4, 0.8)), tint(index, 8))])

    return [sun()] + ring(8, 2.2, make)


def mirrored_pair():
    """Two boxes, one mirrored: too few to batch, so each draws by itself with its winding turned or not."""
    mirror = basenodes.Transform(translation=(-1.6, 0, 0), scale=(-1.0, 1.0, 1.0), children=[
        lit(basenodes.Box(size=(1.0, 1.6, 1.0)), (0.2, 0.7, 0.9))])
    plain = basenodes.Transform(translation=(1.6, 0, 0), children=[
        lit(basenodes.Box(size=(1.0, 1.6, 1.0)), (0.9, 0.7, 0.2))])
    return [sun(), mirror, plain]


def placed_shape():
    """One InstancedShape put down six times, and none put down at all beside it."""
    import numpy as np

    from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices

    angles = np.linspace(0.0, 2.0 * np.pi, 6, endpoint=False)
    where = np.stack([2.4 * np.cos(angles), 2.4 * np.sin(angles), np.zeros(6)], axis=1)
    shape = InstancedShape(
        geometry=basenodes.Cone(bottomRadius=0.5, height=1.2),
        appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.3, 0.7, 0.9))),
        placements=placement_matrices(translations=where, scales=np.linspace(0.6, 1.4, 6)[:, None].repeat(3, 1)))
    empty = InstancedShape(geometry=basenodes.Sphere(radius=3.0), placements=np.zeros((0, 4, 4), 'f'))
    return [sun(), shape, empty]


def spheres_among_glass():
    """Opaque spheres that batch, and a transparent one of the same radius that draws by itself."""
    opaque = ring(6, 2.4, lambda i: lit(basenodes.Sphere(radius=0.6), tint(i, 6)))
    glass = basenodes.Transform(translation=(0, 0, 0.6), children=[
        lit(basenodes.Sphere(radius=0.6), (0.9, 0.2, 0.2), transparency=0.5)])
    return [sun()] + opaque + [glass]


def spheres_on_a_floor(light):
    balls = [basenodes.Transform(translation=(x, 0.5 + 0.4 * (i % 3), z), children=[
        lit(basenodes.Sphere(radius=0.5), tint(i, 8))])
        for i, (x, z) in enumerate([(-3, -1), (-2, 1), (-1, -2), (0, 0), (1, 2), (2, -1), (3, 1), (0, -3)])]
    return [overlooking(), light, floor()] + balls


def sphere_shadows_of_a_sun():
    return spheres_on_a_floor(basenodes.DirectionalLight(direction=(-1, -1, -0.6), intensity=1.0))


def sphere_shadows_of_a_spot():
    return spheres_on_a_floor(basenodes.SpotLight(location=(2, 6, 4), direction=(-0.3, -1, -0.8),
                                                  cutOffAngle=0.9, beamWidth=0.6, intensity=3.0))


INSTANCE_SCENES = {
    'instanced spheres': sphere_field,
    'instanced boxes with maps': mapped_boxes,
    'instanced mirrored boxes': mirrored_boxes,
    'mirrored pair': mirrored_pair,
    'instanced placements': placed_shape,
    'instanced spheres among glass': spheres_among_glass,
    'instanced shadows of a sun': sphere_shadows_of_a_sun,
    'instanced shadows of a spot': sphere_shadows_of_a_spot,
}
