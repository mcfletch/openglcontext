"""What a bake adds to a room lit by its lamp, in a box with a red wall and a green wall (GL).

The room is lit by one lamp and has no environment, so the room as the engine draws it with the lamp on
(``clean``) holds the direct light alone: the cube's shadow is black and the white floor beside the red wall
is as white as the floor beside the green one. A bake of the direct light draws that room. Each bounce adds
light a person can account for: it reaches the shadow, it takes the colour of the wall it came off, and
each adds less than the one before.
"""
import numpy as np
import pytest

from OpenGLContext.passes import lightmapcapture, lightmapcoding
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.lightmap_box import box_room
from tests.unit.lightmap_scenes import DARK

#: Texels to a metre of the baked surfaces, and the spacing of the radiance cubes in texels.
DENSITY = 24.0
STEP = 4

#: Where on the floor the irradiance is read, in metres: in the shadow behind the cube's left side, in
#: the open, in the middle of the room and beside each coloured wall.
SHADOW = (-1.3, -0.2)
OPEN = (1.0, 0.5)
BY_RED = (-1.8, 1.0)
BY_GREEN = (1.8, 1.0)
MIDDLE = (0.0, 1.2)


def lamp_of(children):
    return next(node for node in children if isinstance(node, basenodes.PointLight))


def bake(bounces, capture='auto', size=(32, 32)):
    """``(baked shapes, picture of the baked room)``: the lightmaps installed, the lamp off."""
    children, receivers = box_room()
    with scene_context(children, size=size, environment=DARK) as context:
        baked = lightmapcapture.bake_lightmaps(context, receivers, bounces=bounces, texels_per_unit=DENSITY,
                                               sample_step=STEP, capture=capture)
        for item in baked:
            item.install()
        lamp_of(children).on = False
        return baked, drawn_image(context).astype('d')


def clean_image(size=(32, 32)):
    children, _receivers = box_room()
    with scene_context(children, size=size, environment=DARK) as context:
        return drawn_image(context).astype('d')


def irradiance(baked, where):
    """The irradiance, a colour in linear light, of the floor texel of ``baked[0]`` nearest ``where`` (x, z)."""
    floor = baked[0]
    first = np.asarray(floor.lightmap.texture.image.convert('RGBA'))
    second = np.asarray(floor.lightmap.directionTexture.image.convert('RGBA'))
    ambient, direction, directional = lightmapcoding.decode(first, second)
    row, column = floor.texels.pixel[:, 1], floor.texels.pixel[:, 0]
    facing = np.maximum((direction[row, column] * floor.texels.normal).sum(axis=1), 0.0)
    light = (ambient[row, column] + directional[row, column] * facing[:, None]) * floor.lightmap.intensity
    position = floor.texels.position
    nearest = int(np.argmin((position[:, 0] - where[0]) ** 2 + (position[:, 2] - where[1]) ** 2))
    return light[nearest]


@pytest.fixture(scope='module')
def bakes():
    return {bounces: bake(bounces)[0] for bounces in (0, 1, 3)}


def test_a_bake_of_the_direct_light_is_the_room_lit_by_its_lamp():
    clean = clean_image(size=(160, 120))
    baked_image = bake(0, size=(160, 120))[1]
    assert clean.mean() > 20
    assert np.abs(baked_image - clean).mean() < 0.03 * clean.mean()


def test_the_shadow_of_the_cube_is_dark_in_the_direct_light_and_lit_by_a_bounce(bakes):
    assert irradiance(bakes[0], SHADOW).max() < 1e-3
    shadow = irradiance(bakes[1], SHADOW)
    lit = irradiance(bakes[1], OPEN)
    assert shadow.mean() > 0.05
    assert shadow.mean() < 0.4 * lit.mean()


def test_a_bounce_adds_about_as_much_light_in_the_shadow_as_in_the_open(bakes):
    """The light a bounce adds comes from the whole room, so it is much alike over the floor."""
    added_shadow = irradiance(bakes[1], SHADOW).mean() - irradiance(bakes[0], SHADOW).mean()
    added_open = irradiance(bakes[1], OPEN).mean() - irradiance(bakes[0], OPEN).mean()
    assert 0.6 < added_shadow / added_open < 1.4


def test_the_floor_by_a_coloured_wall_takes_its_colour(bakes):
    def redness(bounces, where):
        light = irradiance(bakes[bounces], where)
        return (light[0] - light[1]) / (light[0] + light[1])

    assert abs(redness(0, BY_RED) - redness(0, BY_GREEN)) < 0.01
    assert redness(1, BY_RED) > redness(1, MIDDLE) + 0.04
    assert redness(1, BY_GREEN) < redness(1, MIDDLE) - 0.03
    assert redness(1, BY_RED) - redness(1, BY_GREEN) > 0.1


def test_each_bounce_adds_less_light_than_the_bounce_before(bakes):
    direct, once, thrice = (irradiance(bakes[count], OPEN).mean() for count in (0, 1, 3))
    assert direct < once < thrice
    assert (thrice - once) / 2 < once - direct


def test_the_colour_shows_in_the_picture():
    clean = clean_image(size=(480, 360))
    _baked, image = bake(3, size=(480, 360))

    def red_less_green(picture, x, y):
        patch = picture[y - 3:y + 4, x - 3:x + 4].reshape(-1, 3).mean(axis=0)
        return patch[0] - patch[1]

    by_red, by_green = (135, 300), (345, 300)
    assert abs(red_less_green(clean, *by_red) - red_less_green(clean, *by_green)) < 6
    assert red_less_green(image, *by_red) - red_less_green(image, *by_green) > 10


def test_the_gpu_capture_and_the_scene_capture_bake_the_same_room():
    gpu, gpu_image = bake(3, 'gpu', size=(160, 120))
    scene, scene_image = bake(3, 'scene', size=(160, 120))
    assert np.abs(gpu_image - scene_image).mean() < 1.5
    for where in (SHADOW, OPEN, BY_RED, BY_GREEN):
        assert irradiance(gpu, where) == pytest.approx(irradiance(scene, where), rel=0.1, abs=0.01)
