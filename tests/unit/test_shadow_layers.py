"""The shared shadow depth array holds the layers the casting lights use.

A driver processes every layer of an array a pass sampled after drawing into it, so an array with
the layers of every light the program could shadow, which is sixteen, costs each frame the work of
the ones nothing draws. The array holds a block of layers for each slot a casting light takes, up to
the cascade budget for a directional light, and one for a spot light.
"""
import numpy as np

from OpenGLContext.capture import read_back_buffer
from OpenGLContext.passes import shadowpool
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def _lit(geometry, colour):
    return basenodes.Shape(geometry=geometry, appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=colour)))


def _scene(*lights):
    balls = [basenodes.Transform(translation=(0.7 * x - 2.5, 0, -2), children=[
        _lit(basenodes.Sphere(radius=0.4), (0.8, 0.3, 0.2))]) for x in range(8)]
    floor = basenodes.Transform(translation=(0, -1, 0), children=[
        _lit(basenodes.Box(size=(20, 0.2, 20)), (0.6, 0.6, 0.6))])
    return [*lights, *balls, floor]


def _drawn(context):
    for _ in range(3):
        context.OnDraw(force=1)
    context.OnDraw(force=1)
    return read_back_buffer(context=context)[0]


def _layers(context):
    return context.drawingPass()._shared_array.layers  # noqa: SLF001 what the pass allocated


def test_one_directional_light_holds_the_layers_of_its_cascades(scene_context):
    light = basenodes.DirectionalLight(direction=(-1, -1, -1))
    with scene_context(_scene(light), size=(96, 96), ibl='off', shadows=True, shadowCascades=2) as context:
        _drawn(context)
        assert _layers(context) == 2


def test_a_second_casting_light_adds_its_block(scene_context):
    sun = basenodes.DirectionalLight(direction=(-1, -1, -1))
    lamp = basenodes.SpotLight(location=(0, 4, 0), direction=(0, -1, 0), cutOffAngle=0.8)
    with scene_context(_scene(sun, lamp), size=(96, 96), ibl='off', shadows=True, shadowCascades=2) as context:
        _drawn(context)
        assert _layers(context) == 5       # the sun's two layers, then the lamp's one at slot 1 (layer 4)


def test_the_picture_is_the_one_a_full_array_draws(scene_context, monkeypatch):
    sun = basenodes.DirectionalLight(direction=(-1, -1, -1))
    lamp = basenodes.SpotLight(location=(0, 4, 0), direction=(0, -1, 0), cutOffAngle=0.8)
    with scene_context(_scene(sun, lamp), size=(96, 96), ibl='off', shadows=True, shadowCascades=2) as context:
        kept = _drawn(context)
    sun = basenodes.DirectionalLight(direction=(-1, -1, -1))
    lamp = basenodes.SpotLight(location=(0, 4, 0), direction=(0, -1, 0), cutOffAngle=0.8)
    monkeypatch.setattr(shadowpool._ShadowMapPoolMixin, '_array_layers', lambda self: 16)  # noqa: SLF001 the array of every slot
    with scene_context(_scene(sun, lamp), size=(96, 96), ibl='off', shadows=True, shadowCascades=2) as context:
        full = _drawn(context)
    assert np.array_equal(kept, full)
    assert kept.std() > 5


def test_a_light_added_later_grows_the_array_and_is_shadowed(scene_context):
    sun = basenodes.DirectionalLight(direction=(-1, -1, -1))
    lamp = basenodes.SpotLight(location=(0, 4, 0), direction=(0, -1, 0), cutOffAngle=0.8, on=False)
    with scene_context(_scene(sun, lamp), size=(96, 96), ibl='off', shadows=True, shadowCascades=2) as context:
        before = _drawn(context)
        assert _layers(context) == 2
        lamp.on = True
        after = _drawn(context)
        assert _layers(context) == 5
        assert not np.array_equal(before, after)
