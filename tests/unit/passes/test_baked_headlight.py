"""A baked scene opened through the loader is lit by its lightmaps alone: a wall looks the same from any side (GL)."""
import numpy as np
import pytest

from OpenGLContext.loaders import gltf
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.lightmap_scenes import DARK, directional_lightmap, glb_with_scene_extras

CENTRE = np.array([0.0, 0.0, 0.0])


def _turned_to_face(eye):
    """The orientation (axis, angle) that looks from ``eye`` at the wall's centre."""
    direction = CENTRE - eye
    direction /= np.linalg.norm(direction)
    axis = np.cross([0.0, 0.0, -1.0], direction)
    length = np.linalg.norm(axis)
    angle = float(np.arctan2(length, direction @ [0.0, 0.0, -1.0]))
    return tuple(axis / length if length > 1e-9 else np.array([0.0, 1.0, 0.0])) + (angle,)


def wall_levels(extras, degrees=(0, 45, 70)):
    """The level of the wall's centre seen from each of ``degrees`` off its normal, for a baked wall opened through the loader."""
    lightmap = directional_lightmap((0.04, 0.04, 0.04), (0.0, 0.0, 1.0), (0.12, 0.12, 0.12))
    scene = gltf.load_gltf(glb_with_scene_extras(extras, lightmap))
    levels = []
    with scene_context([basenodes.Viewpoint(position=(0.0, 0.0, 3.0)), scene.group], size=(200, 200), environment=DARK) as context:
        for angle in degrees:
            turn = np.radians(angle)
            eye = 3.0 * np.array([np.sin(turn), 0.0, np.cos(turn)])
            context.platform.setPosition(tuple(eye))
            context.platform.setOrientation(_turned_to_face(eye))
            levels.append(float(drawn_image(context).astype('d')[90:111, 90:111].mean()))
    return levels


def test_a_baked_wall_looks_the_same_from_every_side():
    levels = wall_levels({'OGLC_headlight': False})
    assert min(levels) > 30
    assert max(levels) < 1.06 * min(levels)


def test_a_scene_that_says_nothing_has_a_headlight_that_lights_what_faces_the_camera():
    levels = wall_levels({})
    assert levels[0] > 1.3 * levels[-1]
