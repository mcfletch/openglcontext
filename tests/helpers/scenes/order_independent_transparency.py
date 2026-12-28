"""Order-independent transparency."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, lettering, lit, sun
from tests.helpers.scenes.transmission import glass, stripes


def veil(at, colour, radius=1.0, transparency=0.5):
    return basenodes.Transform(translation=at, children=[lit(basenodes.Sphere(radius=radius), colour, transparency=transparency)])


def overlapping_veils():
    """Three spheres of equal opacity that overlap: weighted blending mixes them evenly whichever is drawn first."""
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            veil((-0.7, 0.0, 0.0), (0.9, 0.1, 0.1)), veil((0.7, 0.0, 0.1), (0.1, 0.9, 0.1)),
            veil((0.0, 0.8, 0.2), (0.1, 0.1, 0.9))]


def overlapping_veils_in_another_order():
    first, second, third = overlapping_veils()[2:]
    return [*overlapping_veils()[:2], third, first, second]


def veils_of_different_opacity():
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            veil((-0.7, 0.0, 0.0), (0.9, 0.8, 0.1), transparency=0.8),
            veil((0.7, 0.0, 0.1), (0.1, 0.8, 0.9), transparency=0.3)]


def veils_in_front_of_a_box():
    box = basenodes.Transform(translation=(0.0, 0.0, -1.5), children=[lit(basenodes.Box(size=(2.5, 2.5, 1.0)), (0.8, 0.8, 0.2))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), box,
            veil((-0.6, 0.0, 0.5), (0.9, 0.1, 0.1)), veil((0.6, 0.3, 0.6), (0.1, 0.2, 0.9))]


def veils_behind_a_box():
    """What is behind an opaque surface is not drawn by the weighted pass, which tests against the opaque depth."""
    box = basenodes.Transform(translation=(0.8, 0.0, 1.5), children=[lit(basenodes.Box(size=(1.4, 3.0, 1.0)), (0.8, 0.8, 0.2))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), box,
            veil((-0.4, 0.0, 0.0), (0.9, 0.1, 0.1)), veil((0.4, 0.2, -0.2), (0.1, 0.2, 0.9))]


def a_pane_that_shows_both_its_sides():
    """A quad that is not solid, tilted so that its two layers cover one another."""
    pane = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-1.5, -1.5, 0), (1.5, -1.5, 0), (1.5, 1.5, 0), (-1.5, 1.5, 0)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False)
    shape = basenodes.Shape(appearance=basenodes.Appearance(
        material=basenodes.Material(diffuseColor=(0.2, 0.6, 0.9), transparency=0.5)), geometry=pane)
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            basenodes.Transform(rotation=(0, 1, 0, 0.5), children=[shape]),
            veil((0.0, 0.0, 0.4), (0.9, 0.3, 0.1))]


def veils_and_text():
    """Text blends in order: between the first sphere and the other two, it ends one weighted run and a second begins."""
    return [*overlapping_veils(), basenodes.Transform(translation=(0.0, 0.0, 0.05), children=[
        lettering(('Engine',), (1, 1, 1), size=1.2)])]


def veils_and_glass():
    return [*stripes(), glass(radius=1.0, at=(-0.6, 0.0, 0.0)), veil((0.6, 0.0, 1.0), (0.9, 0.2, 0.2)), veil((0.9, 0.2, 1.5), (0.2, 0.9, 0.2))]


def veils_over_a_clear_sky():
    return [basenodes.Background(skyColor=[(0.9, 0.3, 0.1)], transparency=1.0), *overlapping_veils()]


OIT_SCENES = {
    'weighted veils': overlapping_veils,
    'weighted veils in another order': overlapping_veils_in_another_order,
    'weighted veils of different opacity': veils_of_different_opacity,
    'weighted veils in front of a box': veils_in_front_of_a_box,
    'weighted veils behind a box': veils_behind_a_box,
    'weighted pane of two layers': a_pane_that_shows_both_its_sides,
    'weighted veils and text': veils_and_text,
    'weighted veils and glass': veils_and_glass,
    'weighted veils over a clear sky': veils_over_a_clear_sky,
    'weighted veils with bloom': overlapping_veils,
    'weighted veils at a stronger exposure': overlapping_veils,
    'veils blended in order': overlapping_veils,
    'veils blended in order in another order': overlapping_veils_in_another_order,
}
for _name in OIT_SCENES:
    DEFINITIONS[_name] = {'orderIndependentTransparency': True, 'transmission': 'full'}
DEFINITIONS['weighted veils with bloom'] = {'orderIndependentTransparency': True, 'bloom': True}
DEFINITIONS['weighted veils at a stronger exposure'] = {'orderIndependentTransparency': True, 'exposure': 2.0}
DEFINITIONS['veils blended in order'] = {'orderIndependentTransparency': False}
DEFINITIONS['veils blended in order in another order'] = {'orderIndependentTransparency': False}
SCENES.update(OIT_SCENES)
