"""Scenes of many lights over a floor, for the tests of the light buffer, its tiles and the emissive lights."""
import math

import numpy as np

from OpenGLContext.scenegraph.basenodes import (
    Appearance, Box, Coordinate, IndexedFaceSet, NavigationInfo, PointLight, Shape, Sphere, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def stone(colour=(0.8, 0.8, 0.8), roughness=0.7):
    return Appearance(material=PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=roughness))


def neon_appearance(colour=(1.0, 0.15, 0.1), strength=6.0):
    return Appearance(material=PhysicalMaterial(baseColor=(0.05, 0.05, 0.05), emissiveColor=colour, emissiveStrength=strength))


def lamps(count, side=10.0, height=1.2, radius=3.0, intensity=3.0, seed=7):
    """``count`` coloured point lights over a square of ``side``; the lights reach the ``radius`` from them, which 100 leaves to their attenuation."""
    rng = np.random.default_rng(seed)
    found = []
    for _ in range(count):
        x, z = (rng.random(2) - 0.5) * side
        colour = tuple(float(v) for v in 0.3 + 0.7 * rng.random(3))
        found.append(PointLight(location=(float(x), height, float(z)), color=colour, intensity=intensity,
                                attenuation=(0.0, 0.0, 1.0), radius=radius))
    return found


def floor():
    return Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(14.0, 0.2, 14.0)), appearance=stone())])


def boxes(count=12, seed=3):
    rng = np.random.default_rng(seed)
    found = []
    for _ in range(count):
        x, z = (rng.random(2) - 0.5) * 9.0
        found.append(Transform(translation=(float(x), 0.5, float(z)), children=[
            Shape(geometry=Box(size=(1.0, 1.0, 1.0)), appearance=stone((0.7, 0.4, 0.3), 0.4))]))
    return found


def overhead():
    return [Viewpoint(position=(0.0, 9.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False)]


def lit_floor(lights, boxes_count=12):
    """The floor and boxes seen from above, under ``lights``."""
    return [*overhead(), *lights, floor(), *boxes(boxes_count)]


def neon_strip(strength=6.0, colour=(1.0, 0.15, 0.1), length=5.0):
    return Transform(translation=(0.0, 1.6, -1.0), children=[
        Shape(geometry=Box(size=(length, 0.08, 0.08)), appearance=neon_appearance(colour, strength))])


def neon_street():
    """A strip of neon over a floor, with a box and a post that shadow part of it, seen from above and in front."""
    return [
        Viewpoint(position=(0.0, 7.0, 4.0), orientation=(1.0, 0.0, 0.0, -1.0)), NavigationInfo(headlight=False),
        floor(), neon_strip(),
        Transform(translation=(-1.2, 0.5, 0.2), children=[Shape(geometry=Box(size=(1.0, 1.0, 1.0)), appearance=stone((0.7, 0.5, 0.4), 0.4))]),
        Transform(translation=(1.5, 0.8, 0.5), children=[Shape(geometry=Box(size=(0.6, 1.6, 0.6)), appearance=stone((0.4, 0.5, 0.7), 0.4))]),
    ]


def glowing_panel(facing_down=True, strength=6.0):
    """A one-sided square of light a metre and a half over the floor, facing down onto it or up away from it, seen from overhead."""
    corners = [(-1.0, 1.5, -1.0), (1.0, 1.5, -1.0), (1.0, 1.5, 1.0), (-1.0, 1.5, 1.0)]
    order = [0, 1, 2, 3, -1] if facing_down else [3, 2, 1, 0, -1]
    panel = Shape(geometry=IndexedFaceSet(coord=Coordinate(point=corners), coordIndex=order, solid=True),
                  appearance=neon_appearance((1.0, 0.9, 0.8), strength))
    return [Viewpoint(position=(0.0, 4.0, 6.0), orientation=(1.0, 0.0, 0.0, -0.6)), NavigationInfo(headlight=False), floor(), panel]


def mirror_hall(near_lights):
    """A mirror ahead of the camera that reflects a wall behind it, which only the ``near_lights`` point lights at the wall light.

    Eight other lights are too far from the wall to reach it, so the wall is lit only by the lights after the eighth.
    """
    far = [PointLight(location=(-9.0 + index, 1.0, -30.0), intensity=3.0, attenuation=(0.0, 0.0, 1.0), radius=1.0) for index in range(8)]
    near = [PointLight(location=(-1.5 + index, 1.0, 3.5), color=(1.0, 0.9, 0.7), intensity=4.0, attenuation=(0.0, 0.0, 1.0), radius=5.0)
            for index in range(near_lights)]
    mirror = Appearance(material=PhysicalMaterial(baseColor=(0.95, 0.95, 0.95), metallic=1.0, roughness=0.04))
    return [
        Viewpoint(position=(0.0, 1.0, 0.0), orientation=(0.0, 1.0, 0.0, 0.0)), NavigationInfo(headlight=False),
        *far, *near,
        Transform(translation=(0.0, 1.0, -3.0), children=[Shape(geometry=Box(size=(6.0, 3.0, 0.1)), appearance=mirror)]),
        Transform(translation=(0.0, 1.0, 5.0), children=[Shape(geometry=Box(size=(12.0, 4.0, 0.1)), appearance=stone())]),
    ]


def lit_column(bulbs=40):
    """A column beside a neon strip over a rough floor, under coloured bulbs: the surfaces whose traced shadows and reflections show noise.

    The camera looks at the column and the floor before it; the strip is a metre from the column.
    """
    rng = np.random.default_rng(11)
    lamps_over = []
    for index in range(bulbs):
        x, z = rng.uniform(-3.0, 3.0), rng.uniform(-3.5, 1.5)
        colour = (1.0, 0.25, 0.2) if index % 3 == 0 else (0.2, 0.5, 1.0) if index % 3 == 1 else (0.9, 0.8, 0.2)
        lamps_over.append(PointLight(location=(float(x), 2.6, float(z)), color=colour, intensity=110.0 / bulbs, attenuation=(0.0, 0.0, 1.0), radius=30.0))
        lamps_over.append(Transform(translation=(float(x), 2.6, float(z)), children=[
            Shape(geometry=Sphere(radius=0.08), appearance=neon_appearance(colour, 2.0), castShadow=False)]))
    floor_look = Appearance(material=PhysicalMaterial(baseColor=(0.35, 0.35, 0.37), metallic=0.0, roughness=0.25))
    return [
        Viewpoint(position=(0.0, 1.6, 4.5), orientation=(0.0, 1.0, 0.0, 0.0)), NavigationInfo(headlight=False),
        *lamps_over,
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(30.0, 0.2, 30.0)), appearance=floor_look)]),
        Transform(translation=(0.0, 1.5, -2.0), children=[Shape(geometry=Box(size=(0.5, 3.0, 0.5)), appearance=stone((0.8, 0.8, 0.82), 0.6))]),
        Transform(translation=(1.2, 2.2, -2.0), children=[Shape(geometry=Box(size=(0.1, 3.0, 0.1)), appearance=neon_appearance((1.0, 0.1, 0.05), 9.0))]),
    ]


def galvanised_column(bulbs=40):
    """A galvanised column of brushed metal, whose roughness runs in streaks, between a red and a blue neon strip and under ``bulbs``
    coloured bulbs, seen from 2 m: a surface that is all specular light, under more lights than a pixel shades one by one."""
    from OpenGLContext.scenegraph import surfaces
    rng = np.random.default_rng(13)
    metal = surfaces.pbr_material(surfaces.brushed_metal(256, (0.55, 0.57, 0.58), 0.55), roughness=1.0, metallic=1.0)
    found = [Viewpoint(position=(0.0, 1.5, 1.6), orientation=(0.0, 1.0, 0.0, 0.0)), NavigationInfo(headlight=False)]
    for index in range(bulbs):
        x, z = float(rng.uniform(-2.5, 2.5)), float(rng.uniform(-3.0, 1.5))
        colour = (1.0, 0.25, 0.2) if index % 3 == 0 else (0.2, 0.5, 1.0) if index % 3 == 1 else (0.9, 0.8, 0.2)
        found.append(PointLight(location=(x, 2.6, z), color=colour, intensity=100.0 / bulbs, attenuation=(0.0, 0.0, 1.0), radius=30.0))
        found.append(Transform(translation=(x, 2.6, z), children=[Shape(geometry=Sphere(radius=0.08), appearance=neon_appearance(colour, 2.0),
                                                                           castShadow=False)]))
    found.append(Transform(translation=(0.0, -0.1, 0.0), children=[
        Shape(geometry=Box(size=(30.0, 0.2, 30.0)), appearance=Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.2, 0.22), metallic=0.0,
                                                                                                   roughness=0.8)))]))
    found.append(surfaces.shape(surfaces.cylinder(0.3, 3.0, sides=32, repeat=1.0), metal, translation=(0.0, 1.5, -0.5)))
    for x, colour in ((-0.7, (1.0, 0.1, 0.05)), (0.7, (0.1, 0.2, 1.0))):
        found.append(Transform(translation=(x, 1.6, -0.5), children=[
            Shape(geometry=Box(size=(0.08, 2.8, 0.08)), appearance=neon_appearance(colour, 9.0))]))
    return found


def ripple(size=128, tilt=0.15, seed=3):
    """A tangent-space normal map of smooth random ripples, as a texture: ``tilt`` is how far the normals lean at most."""
    from PIL import Image, ImageFilter

    from OpenGLContext.scenegraph.imagedata import ImageDataTexture
    rng = np.random.default_rng(seed)
    height = np.asarray(Image.fromarray((rng.random((size, size)) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.5)), np.float32) / 255.0 - 0.5
    height /= np.abs(height).max() + 1e-6
    slope_x = np.roll(height, -1, 1) - np.roll(height, 1, 1)
    slope_y = np.roll(height, -1, 0) - np.roll(height, 1, 0)
    normal = np.stack([-slope_x * tilt * 4, -slope_y * tilt * 4, np.ones_like(height)], -1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    return ImageDataTexture(image=Image.fromarray(((normal * 0.5 + 0.5) * 255).astype(np.uint8)))


def rippled_ground(count=20, roughness=0.3, seed=5):
    """A rough reflective ground with a rippled normal map under ``count`` small, very bright bulbs (an emissive sphere and a light each),
    seen from a low camera so that the ground reflects them."""
    rng = np.random.default_rng(seed)
    ground = Appearance(material=PhysicalMaterial(baseColor=(0.12, 0.12, 0.13), metallic=0.0, roughness=roughness, normalTexture=ripple()))
    bulb = Appearance(material=PhysicalMaterial(baseColor=(0.05, 0.05, 0.05), emissiveColor=(1.0, 0.8, 0.5), emissiveStrength=60.0))
    found = [Viewpoint(position=(0.0, 0.8, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(6.0))), NavigationInfo(headlight=False),
             Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(40.0, 0.2, 40.0)), appearance=ground)])]
    for _ in range(count):
        x, z = float(rng.random() * 12 - 6), float(rng.random() * 10 - 6)
        found.append(Transform(translation=(x, 1.2, z), children=[Shape(geometry=Sphere(radius=0.12), appearance=bulb)]))
        found.append(PointLight(location=(x, 1.2, z), color=(1.0, 0.8, 0.5), intensity=2.0, attenuation=(0.0, 0.0, 1.0), radius=3.0))
    return found


def bright_dusk_sky(strength=3.0):
    """A linear panorama of a dusk sky whose horizon is ``strength`` times a radiance of about 1, over a dark ground."""
    rows = np.linspace(0, 1, 32)[:, None, None]
    zenith, horizon, ground = np.array([0.03, 0.025, 0.12]), np.array([1.1, 0.42, 0.5]), np.array([0.03, 0.025, 0.035])
    sky = zenith + (horizon - zenith) * np.clip(rows / 0.5, 0, 1) ** 3
    return np.repeat(np.where(rows < 0.5, sky, ground) * strength, 64, axis=1).astype(np.float32)


def coated_hood(with_hood=True, strength=3.0):
    """A flattened sphere of blue paint under a mirror clear coat on dark asphalt, under a bright dusk sky: a curved panel."""
    from OpenGLContext.scenegraph.hdrbackground import HDRBackground
    paint = Appearance(material=PhysicalMaterial(baseColor=(0.05, 0.1, 0.4), metallic=0.0, roughness=0.5, clearcoat=1.0, clearcoatRoughness=0.03))
    asphalt = Appearance(material=PhysicalMaterial(baseColor=(0.08, 0.08, 0.09), metallic=0.0, roughness=0.8))
    found = [HDRBackground(image=bright_dusk_sky(strength)), Viewpoint(position=(0.0, 1.6, 4.0), orientation=(1.0, 0.0, 0.0, -math.radians(14.0))),
             NavigationInfo(headlight=False),
             Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(60.0, 0.2, 60.0)), appearance=asphalt)])]
    if with_hood:
        found.append(Transform(translation=(0.0, 0.55, 0.0), scale=(1.1, 0.3, 1.6), children=[Shape(geometry=Sphere(radius=1.0), appearance=paint)]))
    return found
