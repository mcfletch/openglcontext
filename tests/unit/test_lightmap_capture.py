"""Capturing radiance for a bake (GL): the cube's texels are the directions the baker weights them by."""
import numpy as np
import pytest

from OpenGLContext.passes import lightmapbake, lightmapcapture
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import scene_context
from tests.unit.lightmap_scenes import DARK


def lamp_at(position, radius=0.4):
    material = basenodes.Material(emissiveColor=(1.0, 1.0, 1.0), diffuseColor=(0.0, 0.0, 0.0))
    return basenodes.Transform(translation=position, children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=material), geometry=basenodes.Sphere(radius=radius))])


@pytest.mark.parametrize('direction', [(1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (-0.6, 0.5, 0.62), (0.3, 0.2, -0.9)])
def test_a_bright_body_is_seen_in_the_texels_whose_directions_point_at_it(direction):
    toward = np.asarray(direction) / np.linalg.norm(direction)
    centre = np.array([0.5, 0.2, -0.3])
    scene = [basenodes.NavigationInfo(headlight=False, type=['NONE']), lamp_at(tuple(centre + 3.0 * toward))]
    with scene_context(scene, size=(32, 32), environment=DARK) as context:
        faces = lightmapcapture.capture_cubes(context, [centre], 32)[0]
    luminance = faces.mean(axis=-1)
    directions = lightmapbake.cube_directions(32)
    bright = luminance > 0.5 * luminance.max()
    mean = directions[bright].mean(axis=0)
    mean /= np.linalg.norm(mean)
    assert luminance.max() > 0.5
    assert np.degrees(np.arccos(np.clip(mean @ toward, -1, 1))) < 3.0


def test_the_light_a_lamp_gives_each_side_is_read_from_the_cube():
    scene = [basenodes.NavigationInfo(headlight=False, type=['NONE']), lamp_at((0.0, 3.0, 0.0), 0.5)]
    with scene_context(scene, size=(32, 32), environment=DARK) as context:
        faces = lightmapcapture.capture_cubes(context, [(0.0, 0.0, 0.0)], 32)
    cube = lightmapbake.ambient_cube(faces[0])
    assert cube[2].min() > 0.01
    assert cube[3].max() < 1e-3
    assert cube[2, 0] > 10 * cube[0, 0]


def test_the_scenes_lights_are_read_in_the_world():
    from OpenGLContext.scenegraph import light as lamps
    scene = [basenodes.Transform(translation=(1.0, 2.0, 3.0), children=[
        lamps.PointLight(location=(0.5, 0.0, 0.0), color=(1.0, 0.5, 0.0), intensity=2.0, attenuation=(0.0, 0.0, 1.0)),
        lamps.DirectionalLight(direction=(0.0, -1.0, 0.0), color=(1.0, 1.0, 1.0), intensity=3.0),
        lamps.PointLight(on=False)])]
    with scene_context(scene, size=(32, 32), environment=DARK) as context:
        found = lightmapcapture.bake_lights(context.getSceneGraph())
    kinds = sorted(light.kind for light in found)
    assert kinds == ['directional', 'point']
    point = next(light for light in found if light.kind == 'point')
    assert point.position == pytest.approx((1.5, 2.0, 3.0))
    assert point.color == pytest.approx((2.0, 1.0, 0.0))
    assert point.attenuation == (0.0, 0.0, 1.0)


def _floor_shape():
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
    material = PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=1.0)
    return basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=basenodes.Box(size=(4.0, 0.2, 4.0)))


def test_a_bake_with_no_lamp_and_no_bounce_holds_no_light():
    floor = _floor_shape()
    scene = [basenodes.NavigationInfo(headlight=False, type=['NONE']), floor]
    with scene_context(scene, size=(32, 32), environment=DARK) as context:
        baked = lightmapcapture.bake_lightmaps(context, [floor], texels_per_unit=2.0, size=16, bounces=0)
    assert not baked[0].holds_light


def test_a_lamp_gives_a_bake_with_no_bounce_light():
    from OpenGLContext.scenegraph import light as lamps
    floor = _floor_shape()
    scene = [lamps.DirectionalLight(direction=(0.0, -1.0, 0.0), color=(1.0, 1.0, 1.0), intensity=2.0), floor]
    with scene_context(scene, size=(32, 32), environment=DARK) as context:
        baked = lightmapcapture.bake_lightmaps(context, [floor], texels_per_unit=2.0, size=16, bounces=0)
    assert baked[0].holds_light


def _lit_room():
    from OpenGLContext.scenegraph import light as lamps
    floor = _floor_shape()
    return [lamps.DirectionalLight(direction=(0.3, -1.0, 0.2), color=(1.0, 0.9, 0.8), intensity=2.0), floor,
            lamp_at((1.0, 1.5, -0.5), 0.3), lamp_at((-1.2, 0.8, 1.0), 0.2)]


CENTRES = [(0.0, 0.6, 0.0), (1.0, 0.5, 1.0), (-1.0, 1.0, -0.5), (0.5, 0.3, -1.2), (-0.5, 0.7, 0.8), (1.4, 1.1, 0.0),
           (0.0, 2.0, 0.0), (-1.4, 0.4, 1.4), (0.8, 0.9, -0.9), (-0.2, 1.3, 0.3)]


def test_cubes_captured_together_are_the_cubes_captured_one_at_a_time():
    with scene_context(_lit_room(), size=(32, 32), environment=DARK) as context:
        alone = lightmapcapture.capture_cubes(context, CENTRES, 16, per_frame=1)
        together = lightmapcapture.capture_cubes(context, CENTRES, 16, per_frame=8)
    assert together.shape == alone.shape == (len(CENTRES), 6, 16, 16, 3)
    assert alone.max() > 0.5
    # a batch fits its shadow maps about the batch's middle and a single capture about its own, so the texels at a shadow's edge may differ
    differing = np.abs(together - alone) > 2e-3 + 2e-3 * np.abs(alone)
    assert differing.mean() < 0.005
    assert np.abs(together - alone).max() < 0.1


def test_cubes_captured_together_take_a_frame_for_all_of_a_batch():
    with scene_context(_lit_room(), size=(32, 32), environment=DARK) as context:
        drawn = []
        original = context.OnDraw
        context.OnDraw = lambda *args, **kwargs: (drawn.append(1), original(*args, **kwargs))[1]
        lightmapcapture.capture_cubes(context, CENTRES, 16, per_frame=8)
    assert len(drawn) <= 6
