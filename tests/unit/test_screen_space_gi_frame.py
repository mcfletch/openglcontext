"""A context drawing a white floor beside a glowing red wall with screenSpaceGI on (GL): the floor takes the wall's colour."""
import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = 96


def room():
    """A pale plaster floor in front of a wall that glows red."""
    plaster = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.85, 0.82, 0.78), metallic=0.0, roughness=0.9))
    glow = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=0.9,
                                                          emissiveColor=(1.0, 0.05, 0.03), emissiveStrength=3.0))
    floor = basenodes.Transform(translation=(0, -0.1, 0), children=[
        basenodes.Shape(appearance=plaster, geometry=basenodes.Box(size=(10, 0.2, 10)))])
    wall = basenodes.Transform(translation=(0, 2.0, -3.0), children=[
        basenodes.Shape(appearance=glow, geometry=basenodes.Box(size=(10, 4, 0.2)))])
    look = basenodes.Viewpoint(position=(0, 3.5, 5), orientation=(1, 0, 0, -0.55))
    return [look, floor, wall]


def frames(count, **definition):
    with scene_context(room(), size=(SIZE, SIZE), **definition) as context:
        return [drawn_image(context).astype(int) for _ in range(count)]


def floor_pixels(plain):
    """The pixels that are plaster floor: lit, and not red, in the picture drawn without the option."""
    return (plain.sum(axis=2) > 90) & (plain[..., 0] - plain[..., 2] < 40)


def floor_redness(image, where):
    return float((image[..., 0] - image[..., 2])[where].mean())


def test_the_floor_takes_colour_from_the_wall_once_there_is_a_frame_to_gather_from():
    plain = frames(1)[0]
    bounced = frames(6, screenSpaceGI=True)
    where = floor_pixels(plain)
    assert where.sum() > 300
    assert floor_redness(bounced[-1], where) > floor_redness(plain, where) + 0.7


def test_the_first_frame_has_nothing_to_gather_from_and_draws_as_without_the_option():
    plain = frames(1)[0]
    first = frames(1, screenSpaceGI=True)[0]
    assert np.abs(plain - first).max() <= 3


def test_bounce_with_the_other_options_and_upscaling_draws():
    sequence = frames(8, screenSpaceGI=True, screenSpaceReflections=True, ambientOcclusion='gtao',
                      temporalAA='taau', renderScale=0.5)
    assert np.isfinite(sequence[-1]).all()
    plain = frames(1)[0]
    assert floor_redness(sequence[-1], floor_pixels(plain)) > floor_redness(plain, floor_pixels(plain)) + 0.4
