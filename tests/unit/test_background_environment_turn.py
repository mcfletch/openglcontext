"""A metal reflects the environment of the bound background, turned as the background is.

A background inside a rotating ``Transform`` is drawn turned by that rotation.
The environment its panorama supplies is turned the same way, so a mirror-like
sphere reflects the part of the sky that the turn brought in front of it.  The
test fixes the direction of the turn from what is drawn behind the sphere,
which needs no convention of the panorama's: a background turned by a quarter
turn is the same world as the panorama rolled a quarter of its width, one way
or the other, and the sphere must show what the rolled panorama's sphere shows.
"""
import math

import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.hdrbackground import HDRBackground
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

WIDTH = 128
SIZE = 96
#: Four colours a quarter of the panorama's width each, started an eighth of
#: a turn in so that no axis lies on a seam.
QUARTERS = ((4.0, 0.0, 0.0), (0.0, 4.0, 0.0), (0.0, 0.0, 4.0), (4.0, 4.0, 0.0))


def panorama(roll=0):
    env = np.zeros((WIDTH // 2, WIDTH, 3), np.float32)
    for quarter, colour in enumerate(QUARTERS):
        env[:, quarter * WIDTH // 4:(quarter + 1) * WIDTH // 4] = colour
    return np.roll(env, WIDTH // 8 + roll, axis=1)


def seen(env, angle):
    """The pixel beside a mirror sphere and the pixel at its centre, with ``env`` turned by ``angle`` about Y."""
    mirror = basenodes.Shape(
        geometry=basenodes.Sphere(radius=1.0),
        appearance=basenodes.Appearance(material=PhysicalMaterial(
            baseColor=(1, 1, 1), metallic=1.0, roughness=0.05)))
    turned = basenodes.Transform(rotation=(0, 1, 0, angle),
                                 children=[HDRBackground(image=env)])
    with scene_context([turned, mirror], size=(SIZE, SIZE),
                       environment={'OPENGLCONTEXT_IBL': 'full'}) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        image = drawn_image(context).astype(int)
    return image[SIZE // 2, 6], image[SIZE // 2, SIZE // 2]


def test_the_reflection_turns_with_the_background(gl_context):
    quarter = WIDTH // 4
    sky, reflected = seen(panorama(), math.pi / 2)
    rolled = [seen(panorama(roll), 0) for roll in (quarter, -quarter)]
    assert np.abs(rolled[0][0] - rolled[1][0]).max() > 60, 'the two rolls draw the same sky'
    match = [np.abs(sky - other_sky).max() < 30 for other_sky, _ in rolled]
    assert sum(match) == 1, 'the turned sky matches neither roll: %s' % [sky, rolled]
    expected = rolled[match.index(True)][1]
    assert np.abs(reflected - expected).max() < 30, (
        'sphere shows %s, the same world with the panorama rolled shows %s' % (reflected, expected))
