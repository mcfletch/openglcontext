"""Under a light-probe grid a surface reflects the environment as far as the grid has light along the reflected ray."""
import math

import numpy as np
import pytest

from OpenGLContext.passes import probegrid
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image

SIZE = (64, 64)


def grid_lit_from(toward, colour=(1.0, 1.0, 1.0)):
    """A grid over the whole scene whose probes are lit by `colour` from a cap about the direction `toward`."""
    directions = probegrid.cube_directions(16)
    within = (directions @ np.asarray(toward, 'd')) > math.cos(math.radians(40.0))
    radiance = within[..., None] * (np.asarray(colour, 'd') * 0.6)
    stored, _tiles = probegrid.bake_capture(radiance.astype('f4'), np.full(within.shape, 100.0, 'f4'))
    grid = LightProbeGrid(size=(20.0, 20.0, 20.0), resolution=(2, 2, 2), probesPerFrame=0)
    grid.set_probes(np.tile(np.asarray(stored, 'f4').reshape(1, 9, 3), (8, 1, 1)))
    return grid


def mirror_at_45_degrees():
    """A polished metal slab tipped back, so that the eye on +z sees the reflection of what is above (+y)."""
    material = PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), metallic=1.0, roughness=0.3)
    slab = basenodes.Shape(geometry=basenodes.Box(size=(20.0, 20.0, 0.1)), appearance=basenodes.Appearance(material=material))
    return basenodes.Transform(rotation=(1.0, 0.0, 0.0, -math.pi / 4), children=[slab])


def reflected(scene_context, grid):
    """The mean colour at the middle of the slab, lit by nothing but its reflection."""
    children = [basenodes.NavigationInfo(headlight=False), basenodes.SimpleBackground(color=(0.0, 0.0, 0.0)), mirror_at_45_degrees(), grid]
    with scene_context(children, size=SIZE, environment={'OPENGLCONTEXT_RENDERER': 'pbr'}) as context:
        for _ in range(3):
            picture = drawn_image(context)
    return np.asarray(picture)[24:40, 24:40, :3].reshape(-1, 3).mean(axis=0)


def test_light_along_the_reflected_ray_is_reflected_and_light_elsewhere_is_not(scene_context):
    along_the_ray = reflected(scene_context, grid_lit_from((0.0, 1.0, 0.0)))
    from_behind_the_eye = reflected(scene_context, grid_lit_from((0.0, 0.0, 1.0)))
    assert along_the_ray.mean() > 60.0
    assert from_behind_the_eye.mean() < 0.5 * along_the_ray.mean()


def test_a_reflection_takes_the_colour_of_the_light_the_grid_has_there(scene_context):
    red, green, blue = reflected(scene_context, grid_lit_from((0.0, 1.0, 0.0), colour=(1.0, 0.1, 0.1)))
    assert red > 2.0 * green and red > 2.0 * blue
