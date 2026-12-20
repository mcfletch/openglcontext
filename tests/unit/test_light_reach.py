"""A listed light is cut off at its reach by a distance in the grid's units, which is the distance the lit program measured in eye space.

The cut is made on the one fetch of the light's position and reach, ahead of the transform that places the light in eye space.
"""
import numpy as np
import pytest

from OpenGLContext.passes import pbrpass
from tests.unit.test_many_lights_gl import LAMPS, camera, drawn, floor, lamp, physical, surroundings

NEW = """    vec3 away = place.xyz - walk.gridPosition;
    if (place.w > 0.0 && dot(away, away) > place.w * place.w) return false;
    vec3 centre = (eyeFromGrid * vec4(place.xyz, 1.0)).xyz;
"""
OLD = """    vec3 centre = (eyeFromGrid * vec4(place.xyz, 1.0)).xyz;
    vec3 away = centre - position;
    float reach = place.w * clusterScale.y;
    if (place.w > 0.0 && dot(away, away) > reach * reach) return false;
"""


def _frame(monkeypatch, edit, children):
    real = pbrpass.load_fragment_source

    def edited(filename, *args, **kwargs):
        text = real(filename, *args, **kwargs)
        return edit(text) if filename == 'pbr.frag' else text
    monkeypatch.setattr(pbrpass, 'load_fragment_source', edited)
    return drawn(children)


def _in_eye_space(text):
    assert text.count(NEW) == 1
    return text.replace(NEW, OLD)


@pytest.mark.parametrize('radius', [1.9, 4.5], ids=['lamps apart', 'lamps overlapping'])
def test_the_frame_is_the_one_the_reach_measured_in_eye_space_draws(gl_context, monkeypatch, radius):
    children = surroundings() + [floor(physical())] + [lamp(x, z, radius=radius) for x, z in LAMPS]
    grid = _frame(monkeypatch, lambda text: text, children)
    eye = _frame(monkeypatch, _in_eye_space, children)
    assert np.array_equal(grid, eye), 'the frames differ by up to %d' % np.abs(grid - eye).max()


def test_the_frame_is_lit_by_the_lamps(gl_context, monkeypatch):
    lit = _frame(monkeypatch, lambda text: text, surroundings() + [floor(physical())] + [lamp(x, z) for x, z in LAMPS])
    dark = _frame(monkeypatch, lambda text: text, surroundings() + [floor(physical())])
    assert lit.mean() > dark.mean() + 5


def test_a_camera_off_the_origin_draws_the_same_frame_either_way(gl_context, monkeypatch):
    children = [camera(7.0, -5.0), *surroundings()[1:], floor(physical()), *[lamp(x, z, radius=3.0) for x, z in LAMPS]]
    grid = _frame(monkeypatch, lambda text: text, children)
    eye = _frame(monkeypatch, _in_eye_space, children)
    assert np.array_equal(grid, eye)
