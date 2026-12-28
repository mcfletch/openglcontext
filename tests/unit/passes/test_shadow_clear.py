"""How the shadow depth array is cleared.

A driver that clears one layer of an array at a time marks the whole array for a depth expansion before
the next pass samples it, and an array cleared once as a whole does not need it: on a Radeon 8060S the
lit pass of a moving camera waited 0.4 to 0.9 ms longer for the first. A directional light that is the
only light drawing into the array clears every layer in one call and draws into each layer with the
contents kept. Where the call does not exist (OpenGL ES 3.0 and 3.1) or another light shares the array,
each layer is cleared as it is drawn.
"""
import numpy as np
import pytest

from OpenGLContext.capture import read_back_buffer
from OpenGLContext.passes import shadowcaps
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.stillframe import counting_gl


def _lit(geometry, colour):
    return basenodes.Shape(geometry=geometry, appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=colour)))


def _scene(*lights):
    balls = [basenodes.Transform(translation=(0.7 * x - 2.5, 0, -2), children=[
        _lit(basenodes.Sphere(radius=0.4), (0.8, 0.3, 0.2))]) for x in range(8)]
    floor = basenodes.Transform(translation=(0, -1, 0), children=[
        _lit(basenodes.Box(size=(20, 0.2, 20)), (0.6, 0.6, 0.6))])
    return [*lights, *balls, floor]


def _sun():
    return basenodes.DirectionalLight(direction=(-1, -1, -1))


def _lamp():
    return basenodes.SpotLight(location=(0, 4, 0), direction=(0, -1, 0), cutOffAngle=0.8)


class _Walk:
    """A context whose camera moves a little before each frame, so the cascades are drawn again"""

    def __init__(self, context):
        self.context = context
        self.platform = context.getViewPlatform()
        self.x = 0.0
        for _ in range(3):
            self.frame()

    def frame(self):
        self.x += 0.1
        self.platform.position = (self.x, 0, 10)
        self.context.OnDraw(force=1)
        return read_back_buffer(context=self.context)[0]

    def clears(self):
        with counting_gl(['glClearBufferfv']) as made:
            self.frame()
        return made.calls['glClearBufferfv']


def _without_layered_clear(patched):
    """Make the shadow capabilities those of a driver that cannot attach every layer of an array"""
    real = shadowcaps.ShadowCapabilities.from_render_capabilities.__func__

    def made(cls, caps):
        found = real(cls, caps)
        found.has_layered_clear = False
        return found
    patched.setattr(shadowcaps.ShadowCapabilities, 'from_render_capabilities', classmethod(made))


@pytest.fixture
def walk(scene_context):
    def make(*lights, **settings):
        return scene_context(_scene(*lights), size=(96, 96), ibl='off', shadows=True, shadowCascades=2, **settings)
    return make


def test_a_sun_alone_clears_both_cascades_in_one_call(walk):
    with walk(_sun()) as context:
        assert _Walk(context).clears() == 1


def test_without_the_layered_attachment_each_layer_is_cleared_as_it_is_drawn(walk, monkeypatch):
    _without_layered_clear(monkeypatch)
    with walk(_sun()) as context:
        assert _Walk(context).clears() == 2


def test_a_sun_and_a_lamp_clear_each_layer_as_it_is_drawn(walk):
    with walk(_sun(), _lamp()) as context:
        assert _Walk(context).clears() == 2    # the lamp's map is kept while it and the casters stand still


def test_a_sun_whose_far_cascades_are_kept_clears_the_layers_it_draws(walk):
    with walk(_sun(), shadowFarInterval=3) as context:
        walking = _Walk(context)
        counts = {walking.clears() for _ in range(6)}
    assert 1 in counts and counts <= {1, 2}


@pytest.mark.parametrize('lights', [(_sun,), (_sun, _lamp)])
def test_the_picture_is_the_one_each_layer_cleared_alone_draws(walk, monkeypatch, lights):
    with walk(*(light() for light in lights)) as context:
        walking = _Walk(context)
        whole = [walking.frame() for _ in range(4)]
    with monkeypatch.context() as patched:
        _without_layered_clear(patched)
        with walk(*(light() for light in lights)) as context:
            walking = _Walk(context)
            single = [walking.frame() for _ in range(4)]
    for kept, alone in zip(whole, single):
        assert np.array_equal(kept, alone)
    assert whole[0].std() > 5


def test_a_light_that_leaves_the_array_leaves_nothing_the_next_one_trusts(walk):
    sun = _sun()
    lamp = _lamp()
    with walk(sun, lamp) as context:
        walking = _Walk(context)
        shaded = walking.frame()
        lamp.on = False
        for _ in range(2):
            walking.frame()
        lamp.on = True
        again = walking.frame()
    assert shaded.shape == again.shape and again.std() > 5
