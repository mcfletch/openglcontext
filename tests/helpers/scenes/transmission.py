"""Transmission."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, lit, sun


def stripes():
    """A wall of five colour bars behind the glass, which a refracting sphere bends and a rough one blurs."""
    colours = [(0.9, 0.15, 0.15), (0.95, 0.85, 0.2), (0.2, 0.7, 0.25), (0.15, 0.4, 0.9), (0.85, 0.2, 0.8)]
    bars = [basenodes.Transform(translation=(-2.0 + 1.0 * index, 0.0, -2.0), children=[
        lit(basenodes.Box(size=(0.9, 5.0, 0.4)), colour)]) for index, colour in enumerate(colours)]
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), *bars]


def glass(radius=1.3, at=(0.0, 0.0, 0.0), scale=None, **material):
    """A sphere of transmissive PhysicalMaterial; ``material`` are its fields."""
    fields = {'baseColor': (1.0, 1.0, 1.0), 'roughness': 0.05, 'metallic': 0.0, 'transmission': 1.0,
              'thickness': 0.8, **material}
    shape = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(**fields)),
        geometry=basenodes.Sphere(radius=radius))
    return basenodes.Transform(translation=at, scale=scale or (1.0, 1.0, 1.0), children=[shape])


def clear_glass():
    return [*stripes(), glass()]


def rough_glass():
    return [*stripes(), glass(roughness=0.5)]


def very_rough_glass():
    return [*stripes(), glass(roughness=1.0)]


def tinted_glass():
    return [*stripes(), glass(baseColor=(0.7, 0.9, 1.0))]


def absorbing_glass():
    return [*stripes(), glass(attenuationColor=(0.2, 0.8, 0.3), attenuationDistance=1.2, thickness=1.5)]


def half_transmissive_glass():
    return [*stripes(), glass(transmission=0.5, baseColor=(0.9, 0.7, 0.6))]


def dense_glass():
    return [*stripes(), glass(ior=2.0)]


def thin_glass():
    return [*stripes(), glass(ior=1.1, thickness=0.3)]


def dispersive_glass():
    return [*stripes(), glass(dispersion=20.0, thickness=1.2)]


def scaled_glass():
    """The thickness is in the glass's own units, which a scale of 2 doubles."""
    return [*stripes(), glass(radius=0.65, scale=(2.0, 2.0, 2.0), thickness=0.5)]


def two_panes_of_glass():
    return [*stripes(), glass(radius=1.0, at=(-0.8, 0.0, 0.0)), glass(radius=1.0, at=(0.8, 0.0, 1.5), roughness=0.3)]


def glass_over_a_blended_shape():
    behind = basenodes.Transform(translation=(0.0, 0.0, -0.6), children=[
        lit(basenodes.Sphere(radius=0.8), (0.9, 0.5, 0.1), transparency=0.5)])
    return [*stripes(), behind, glass(at=(0.5, 0.0, 1.0), radius=1.0)]


def glass_in_front_of_a_blended_shape():
    front = basenodes.Transform(translation=(0.5, 0.0, 2.0), children=[
        lit(basenodes.Sphere(radius=0.6), (0.2, 0.9, 0.3), transparency=0.5)])
    return [*stripes(), glass(), front]


def a_dielectric_of_another_index():
    shape = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(
            baseColor=(0.8, 0.2, 0.2), roughness=0.2, metallic=0.0, ior=2.4)),
        geometry=basenodes.Sphere(radius=1.4))
    return [sun(), shape]


def glass_behind_a_box():
    """A box in front of the glass hides the half of it that is behind the box's edge: the glass keeps the opaque depth."""
    wall = basenodes.Transform(translation=(0.9, 0.0, 1.4), children=[lit(basenodes.Box(size=(1.6, 3.0, 0.4)), (0.8, 0.8, 0.2))])
    return [*stripes(), glass(), wall]


def glass_in_the_probe():
    return [*stripes(), glass(roughness=0.2)]


TRANSMISSION_SCENES = {
    'clear glass': clear_glass,
    'rough glass': rough_glass,
    'glass of full roughness': very_rough_glass,
    'tinted glass': tinted_glass,
    'absorbing glass': absorbing_glass,
    'half transmissive glass': half_transmissive_glass,
    'glass of a high index': dense_glass,
    'thin glass of a low index': thin_glass,
    'dispersive glass': dispersive_glass,
    'scaled glass': scaled_glass,
    'two panes of glass': two_panes_of_glass,
    'glass over a blended shape': glass_over_a_blended_shape,
    'glass in front of a blended shape': glass_in_front_of_a_blended_shape,
    'glass behind a box': glass_behind_a_box,
    'clear glass with bloom': clear_glass,
    'clear glass at a stronger exposure': clear_glass,
    'clear glass lit by the probe': glass_in_the_probe,
    'dielectric of another index': a_dielectric_of_another_index,
    'blended glass': clear_glass,
    'glass with transmission off': clear_glass,
}
for _name in TRANSMISSION_SCENES:
    DEFINITIONS[_name] = {'transmission': 'full'}
DEFINITIONS['clear glass with bloom'] = {'transmission': 'full', 'bloom': True}
DEFINITIONS['clear glass at a stronger exposure'] = {'transmission': 'full', 'exposure': 2.0}
DEFINITIONS['clear glass lit by the probe'] = {'transmission': 'full', 'ibl': 'full'}
DEFINITIONS['blended glass'] = {'transmission': 'blend'}
DEFINITIONS['glass with transmission off'] = {'transmission': 'off'}
DEFINITIONS['dielectric of another index'] = {}
SCENES.update(TRANSMISSION_SCENES)
