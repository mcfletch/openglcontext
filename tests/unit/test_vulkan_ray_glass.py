"""Light followed through glass by ray query, in the raster pass of an ``api='vulkan'`` context whose reflections and shadows are traced."""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, NavigationInfo, Shape, Sphere, Transform, UnlitMaterial, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (96, 96)


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def wall(colour, x, width=4.0):
    return Transform(translation=(x, 0.0, -5.0), children=[
        Shape(geometry=Box(size=(width, 8.0, 0.1)), appearance=Appearance(material=UnlitMaterial(emissiveColor=colour)))])


def two_coloured(*glass):
    """A wall that is red on the left and blue on the right, seen through ``glass``."""
    return [Viewpoint(position=(0.0, 0.0, 6.0), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=0.6), NavigationInfo(headlight=False),
            wall((0.3, 0.0, 0.0), -2.0), wall((0.0, 0.0, 0.3), 2.0), *glass]


def glass(**fields):
    return Appearance(material=PhysicalMaterial(**{'baseColor': (1.0, 1.0, 1.0), 'metallic': 0.0, 'roughness': 0.0, 'transmission': 1.0,
                                                   'ior': 1.5, 'thickness': 2.0, **fields}))


def ball(**fields):
    return Shape(geometry=Sphere(radius=1.0), appearance=glass(**fields))


def linear(levels):
    """sRGB levels as linear light."""
    scaled = np.asarray(levels, dtype=float) / 255.0
    return np.where(scaled <= 0.04045, scaled / 12.92, ((scaled + 0.055) / 1.055) ** 2.4)


def drawn(children, frames=3, size=SIZE, **definition):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(children, size=size, api='vulkan', software=True, **{
            'rayTracedReflections': True, 'rayTracedShadows': True, 'shadows': True, 'ibl': 'off', 'transmission': 'full',
            'toneMapping': 'none', **definition}) as context:
        for _ in range(frames):
            picture = drawn_image(context)
        assert not list(getattr(context.windowsystem.device, 'messages', []))
        return picture.astype(float)


#: The columns through the ball half way out on each side, and a column of rows about its middle.
LEFT, RIGHT, ROWS = 36, 59, slice(44, 52)


def test_a_solid_ball_of_glass_turns_what_is_behind_it_round():
    picture = drawn(two_coloured(ball()))
    left, right = picture[ROWS, LEFT].mean(axis=0), picture[ROWS, RIGHT].mean(axis=0)
    assert left[2] > 100 > 30 > left[0], left
    assert right[0] > 100 > 30 > right[2], right


def test_a_sheet_of_glass_shows_what_is_behind_it_where_it_is():
    pane = Shape(geometry=Box(size=(2.0, 2.0, 0.05)), appearance=glass(thickness=0.05))
    bare, through = drawn(two_coloured()), drawn(two_coloured(pane))
    for column in (LEFT, RIGHT):
        there, here = bare[ROWS, column].mean(axis=0), through[ROWS, column].mean(axis=0)
        assert here.argmax() == there.argmax(), (there, here)
        assert linear(here).max() == pytest.approx(0.92 * linear(there).max(), rel=0.03)


def test_a_thin_walled_shape_does_not_bend_light():
    """A ``thickness`` of 0 is a shell with no volume (a car's windows): it shows what is behind it where it is."""
    bare, through = drawn(two_coloured()), drawn(two_coloured(ball(thickness=0.0)))
    for column in (LEFT, RIGHT):
        there, here = bare[ROWS, column].mean(axis=0), through[ROWS, column].mean(axis=0)
        assert here.argmax() == there.argmax(), (there, here)


def test_a_ray_goes_straight_through_the_thin_walls_behind_a_solid():
    """Each side of the thin box reflects 0.04 and again the light sent back from within it, so that it passes 0.923 at each side."""
    box = Transform(translation=(0.0, 0.0, -2.5), children=[Shape(geometry=Box(size=(4.0, 4.0, 1.0)), appearance=glass(thickness=0.0))])
    alone, before = linear(drawn(two_coloured(ball()))), linear(drawn(two_coloured(box, ball())))
    assert before[ROWS, LEFT, 2].mean() / alone[ROWS, LEFT, 2].mean() == pytest.approx(0.923 ** 2, abs=0.03)
    assert before[ROWS, RIGHT, 0].mean() / alone[ROWS, RIGHT, 0].mean() == pytest.approx(0.923 ** 2, abs=0.03)


@pytest.mark.parametrize('thick', [0.05, 0.002])
def test_both_surfaces_of_a_sheet_reflect(thick):
    """At 60 degrees each side of the sheet passes 0.93 of the light by Schlick's reflectance, and the two 0.865."""
    tilted = Transform(rotation=(0.0, 1.0, 0.0, math.radians(60.0)), children=[
        Shape(geometry=Box(size=(4.0, 2.0, thick)), appearance=glass(thickness=thick))])
    ratio = linear(drawn(two_coloured(tilted)))[ROWS, LEFT, 0].mean() / linear(drawn(two_coloured()))[ROWS, LEFT, 0].mean()
    assert ratio == pytest.approx(0.865, abs=0.025)


def test_what_hides_the_end_of_a_ray_from_the_eye_is_not_seen_there():
    """The ray half way out on the left passes a green post and meets the wall where the post hides it from the eye."""
    post = Transform(translation=(0.75, 0.0, -2.0), children=[
        Shape(geometry=Box(size=(0.4, 8.0, 0.1)), appearance=Appearance(material=UnlitMaterial(emissiveColor=(0.0, 0.3, 0.0))))])
    picture = drawn(two_coloured(post, ball()))
    assert picture[ROWS, LEFT, 1].mean() < 10, picture[ROWS, LEFT].mean(axis=0)


def test_a_black_surface_mirrored_in_glass_that_the_picture_does_not_show_adds_no_light():
    """The far side of the ball mirrors black boards beside the camera, out of the picture, over a black wall with one bright place."""
    def board(x, z, size):
        return Transform(translation=(x, 0.0, z), children=[
            Shape(geometry=Box(size=size), appearance=Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=1.0)))])
    room = [board(0.0, -5.0, (40.0, 40.0, 0.1)), board(-8.0, 0.0, (0.1, 40.0, 40.0)), board(8.0, 0.0, (0.1, 40.0, 40.0)), board(0.0, 12.0, (40.0, 40.0, 0.1))]
    bright = Transform(translation=(0.0, 2.0, -4.0), children=[
        Shape(geometry=Box(size=(6.0, 1.0, 0.1)), appearance=Appearance(material=UnlitMaterial(emissiveColor=(1.0, 1.0, 1.0))))])
    eye = [Viewpoint(position=(0.0, 0.0, 6.0), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=0.6), NavigationInfo(headlight=False)]
    # The smallest level of a picture whose sides are powers of 2 is its average.
    picture = drawn([*eye, *room, bright, ball()], size=(128, 128))
    assert picture[:40].max() > 200, 'the bright place is in the picture'
    assert picture[62:66, 62:66].max() < 8, picture[62:66, 62:66].max()


def test_coloured_glass_absorbs_by_the_way_through_it():
    """The ray half way out bends in to a chord of 1.88, over which 0.25 to 2 units leaves 0.27 of the red."""
    clear = drawn(two_coloured(ball()))
    tinted = drawn(two_coloured(ball(attenuationColor=(0.25, 1.0, 1.0), attenuationDistance=2.0)))
    ratio = linear(tinted)[ROWS, RIGHT, 0].mean() / linear(clear)[ROWS, RIGHT, 0].mean()
    assert ratio == pytest.approx(0.27, abs=0.03)


def test_other_rays_pass_glass_by():
    """Glass is in the ray scene under a bit no other ray's mask has: the bounce light and the occlusion under a pane are those of no pane."""
    from OpenGLContext.passes import webgpurays
    others = (webgpurays.CASTS | webgpurays.SEEN | webgpurays.TESTED | webgpurays.THINNED_SEEN | webgpurays.THINNED_CASTS
              | webgpurays.DARK_CASTS | webgpurays.THINNED_DARK_CASTS)
    assert not others & webgpurays.GLASS
