"""How many GL calls a frame of a still scene makes.

A frame of a scene nothing has changed binds what it draws with and draws, and
makes no call for what the frame before left in place. The bounds are what a
frame makes, with room for a driver that answers a state query the engine asks
once; a still frame of 150 shapes that makes more is asking for something per
shape or per cascade.
"""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.stillframe import counting_gl


def _gl_names():
    from OpenGL import GL  # noqa: PLC0415 the names are the binding's
    return [name for name in dir(GL) if name.startswith('gl') and callable(getattr(GL, name))]


def _scene():
    """150 spheres and a floor, with a light"""
    def lit(geometry, colour):
        return basenodes.Shape(geometry=geometry, appearance=basenodes.Appearance(
            material=PhysicalMaterial(baseColor=colour)))
    spheres = [basenodes.Transform(translation=((index % 15 - 7) * 0.6, (index // 15 - 5) * 0.6, -(index % 7) * 0.3),
                                   children=[lit(basenodes.Sphere(radius=0.25), (0.8, 0.3 + 0.05 * (index % 10), 0.2))])
               for index in range(150)]
    floor = basenodes.Transform(translation=(0, -4, 0), children=[lit(basenodes.Box(size=(20, 0.2, 20)), (0.6, 0.6, 0.6))])
    return [basenodes.DirectionalLight(direction=(-1, -1, -1)), *spheres, floor]


def _calls_of_a_still_frame(scene_context, **settings):
    with scene_context(_scene(), size=(96, 96), ibl='off', **settings) as context:
        for _ in range(4):
            context.OnDraw(force=1)
        with counting_gl(_gl_names()) as made:
            context.OnDraw(force=1)
        return made


@pytest.mark.parametrize(('settings', 'most'), [
    ({'shadows': False}, 40),
    ({'shadows': True, 'shadowCascades': 2}, 50),
    ({'shadows': False, 'bloom': True}, 140),
])
def test_a_still_frame_of_150_shapes_makes_few_calls(scene_context, settings, most):
    made = _calls_of_a_still_frame(scene_context, **settings)
    total = sum(made.calls.values())
    assert 5 < total <= most, made.calls
    # One draw for the instanced spheres, one for the floor, and the passes' own.
    assert made.calls['glDrawElementsInstanced'] == 1
    assert np.sum([made.calls[name] for name in made.calls if name.startswith('glDraw')]) <= 16
    assert made.calls['glGetIntegerv'] == 0 and made.calls['glGetError'] == 0
